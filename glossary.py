"""Offline domain glossary and bounded Whisper hints."""
from __future__ import annotations

import json
import re
from pathlib import Path

PATH=Path(__file__).with_name('glossary.json')
OFF='Без словаря'
AUTO='Автоматически (по слайдам)'
DEFAULT='Ихтиология — анатомия и физиология'
MAX_CUSTOM_CHARS=3000
MAX_CANDIDATES_CHARS=2500
MAX_HINT_TOKENS=96

def load_glossary():
    data=json.loads(PATH.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or not all(isinstance(k,str) and isinstance(v,list) and all(isinstance(s,str) for s in v) for k,v in data.items()):
        raise ValueError('Некорректный формат glossary.json')
    return data

def unique_terms(items):
    seen=set(); result=[]
    for item in items:
        term=' '.join(item.split()).strip(' ,;|')
        key=term.casefold().replace('ё','е')
        if not term or len(term)>100 or key in seen:continue
        seen.add(key);result.append(term)
    return result

def custom_terms(text):
    if len(text)>MAX_CUSTOM_CHARS:
        raise ValueError(f'Дополнительные термины: максимум {MAX_CUSTOM_CHARS} символов.')
    return unique_terms(re.split(r'[,;\n\r|]+',text))

def select_terms(profile,custom='',title=''):
    personal=custom_terms(custom)
    if profile==AUTO:return tuple(personal)
    data=load_glossary() if profile!=OFF else {}
    if profile!=OFF and profile not in data:raise ValueError('Неизвестная тема словаря.')
    pool=data.get(profile,[])
    words=set(re.findall(r'[^\W\d_]{4,}',title.casefold().replace('ё','е')))
    def score(term):
        tokens=re.findall(r'[^\W\d_]{4,}',term.casefold().replace('ё','е'))
        return sum(1 for a in tokens if any(a==b or (len(a)>=5 and len(b)>=5 and a[:5]==b[:5]) for b in words))
    ranked=sorted(pool,key=score,reverse=True)
    result=[];used=0
    for term in unique_terms(personal+ranked):
        if used+len(term)+2>MAX_CANDIDATES_CHARS:continue
        result.append(term);used+=len(term)+2
    return tuple(result)

def whisper_hints(model,terms,context=''):
    """Limit hints using the actual Whisper tokenizer; no arbitrary word injection."""
    if not terms and not context:return {}
    tokenizer=getattr(model,'hf_tokenizer',None)
    if tokenizer is None:return {}
    def size(s):return len(tokenizer.encode(s,add_special_tokens=False).ids)
    selected=[]
    for term in unique_terms(terms):
        candidate=', '.join([*selected,term])
        if size(' '+candidate)<=MAX_HINT_TOKENS:selected.append(term)
    hints={}
    if selected:hints['hotwords']=', '.join(selected)
    context=' '.join(context.split())
    if context:
        pieces=context.split()
        while pieces and size(' '+' '.join(pieces))>32:pieces.pop()
        if pieces:hints['initial_prompt']=' '.join(pieces)
    return hints

def normalize(text):
    return text.casefold().replace('ё','е')

def automatic_terms(catalogue,personal,title,texts):
    # Exact matches dominate; conservative five-letter stems handle Russian
    # inflections. No unknown OCR strings are fed to the speech model.
    slide=normalize(' '.join(texts))[:100000]
    title=normalize(title)[:500]
    def words(s):return set(re.findall(r'[^\W_]+',s))
    sw,tw=words(slide),words(title)
    stems={w[:5] for w in sw if len(w)>=6}
    title_stems={w[:5] for w in tw if len(w)>=6}
    scores=[]
    for term in unique_terms(x for group in catalogue.values() for x in group):
        key=normalize(term); parts=words(key)
        if not parts:continue
        exact_slide=bool(re.search(r'(?<!\w)'+re.escape(key)+r'(?!\w)',slide))
        exact_title=bool(re.search(r'(?<!\w)'+re.escape(key)+r'(?!\w)',title))
        score=12*exact_slide+6*exact_title
        if len(parts)>1 and parts<=sw:score+=5
        if len(parts)>1 and parts<=tw:score+=3
        score+=sum(2 for w in parts if len(w)>=6 and w[:5] in stems)
        score+=sum(1 for w in parts if len(w)>=6 and w[:5] in title_stems)
        if score:scores.append((score,term))
    scores.sort(key=lambda x:-x[0])
    result=[];used=0
    for term in unique_terms(list(personal)+[t for _,t in scores]):
        if used+len(term)+2>MAX_CANDIDATES_CHARS:continue
        result.append(term);used+=len(term)+2
    return result

def terms_for_window(catalogue,personal,title,slides,start,end):
    # The last preceding slide remains active until a new slide is shown.
    previous=None;active=[]
    for time,text in slides:
        if time<=start:previous=text
        elif time<end:active.append(text)
        else:break
    if previous:active.insert(0,previous)
    return automatic_terms(catalogue,personal,title,active)


# Explicit observed ASR confusions. A replacement needs local corroboration
# from OCR or surrounding speech; arbitrary fuzzy word rewriting is prohibited.
TERM_CORRECTIONS=(
    (r'\bпосклеочные\s+структуры\b','постклеточные структуры',r'\bпостклеточн\w*\s+структур\w*\b'),
    (r'\bсинститети\b','синцитии',r'\bсинцити\w*\b'),
    (r'\bфитоплангтон\b','фитопланктон',r'\bфитопланктон\w*\b'),
    (r'\bкрасный\s+постный\s+мост\b','красный костный мозг',r'\bкостн\w*\s+мозг\w*\b'),
    (r'\bкрасного\s+постного\s+моста\b','красного костного мозга',r'\bкостн\w*\s+мозг\w*\b'),
    (r'\bэпиталяльная\s+ткань\b','эпителиальная ткань',r'\bэпителиальн\w*\s+ткан\w*\b'),
    (r'\bэпиталяльной\s+ткани\b','эпителиальной ткани',r'\bэпителиальн\w*\s+ткан\w*\b'),
    (r'\bуглекислого\s+гада\b','углекислого газа',r'\b(?:дефицит\s+кислорода|углекисл\w*\s+газ\w*)\b'),
)

def correct_transcript_terms(rows,slides):
    """Retain original chunk rows; return corrected delivery rows and audit."""
    from bisect import bisect_right,bisect_left
    rows=list(rows)
    starts=[float(r[0]) for r in rows]
    slides=sorted((float(t),str(text)) for t,text in slides)
    times=[t for t,_ in slides]
    corrected=[];audit=[]
    for start,end,raw in rows:
        text=str(raw)
        if not any(re.search(p,text,re.I) for p,_,_ in TERM_CORRECTIONS):
            corrected.append((start,end,text));continue
        lo=bisect_left(starts,float(start)-45)
        hi=bisect_right(starts,float(end)+45)
        context=' '.join(str(r[2]) for r in rows[lo:hi])
        a=max(0,bisect_right(times,float(start))-1)
        b=bisect_right(times,float(end)+25)
        context=normalize(context+' '+' '.join(s for _,s in slides[a:b]))
        for pattern,replacement,evidence in TERM_CORRECTIONS:
            if not re.search(evidence,context,re.I):continue
            def change(m):
                value=replacement.capitalize() if m.group()[0].isupper() else replacement
                if m.group().isupper():value=value.upper()
                audit.append({'start':float(start),'end':float(end),'original':m.group(),'corrected':value,'basis':'local slide or transcript context'})
                return value
            text=re.sub(pattern,change,text,flags=re.I)
        corrected.append((start,end,text))
    return corrected,audit


def transcript_review_flags(rows,language=None):
    """Flag suspicious delivery rows without discarding real speech or guessing text."""
    flags=[];previous=None
    for start,end,raw in rows:
        text=str(raw)
        reasons=[]
        if (language in ('ru',None) and len(re.findall(r'[а-яё]',text,re.I))>=3
                and re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0600-\u06ff]',text)):
            reasons.append('mixed unexpected script; check audio')
        key=' '.join(normalize(text).split())
        if (previous is not None and key and key==previous[2] and
                0<=float(start)-previous[1]<=3 and float(end)-float(start)<=.12 and
                len(re.findall(r'[^\W_]+',text))>=2):
            reasons.append('very short repeated subtitle; check audio')
        for reason in reasons:
            flags.append({'start':float(start),'end':float(end),'reason':reason,'text':text})
        previous=(float(start),float(end),key)
    return flags

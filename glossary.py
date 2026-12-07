"""Offline domain glossary and bounded Whisper hints."""
from __future__ import annotations

import json
import re
from pathlib import Path

PATH=Path(__file__).with_name('glossary.json')
OFF='Без словаря'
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

"""Real CPU Whisper stress tests and a normal-frame-rate video fixture."""
from __future__ import annotations
import argparse
import csv
import json
import re
import threading
from pathlib import Path

import numpy as np
import wave

import core
from stress_test import measured, ff

def report(root, data):
    (root/'report.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False),flush=True)

def run_job(video, root, opt, stop=None, log=print):
    return core.process(video, root/'results', opt, stop or threading.Event(),
                        lambda *_: None, log)

def read_audio(path):
    with wave.open(str(path),'rb') as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1,2,16000)
        return f.readframes(f.getnframes())

def speech_case(root, fixture, language, long, model=None):
    # Generate a seekable PCM timeline with known speech placements. Long
    # test spans two genuine production chunk boundaries, not mocked chunks.
    clean=root/'voice.wav'
    ff(['-i',str(fixture),'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(clean)])
    voice=read_audio(clean)
    assert len(voice)>32000
    voice_seconds=len(voice)/32000
    voice_samples=np.frombuffer(voice,dtype='<i2').astype(np.float32)/32768
    print('Fixture RMS:',float(np.sqrt(np.mean(voice_samples**2))), 'peak:',float(np.max(np.abs(voice_samples))),flush=True)
    assert voice_seconds<25,voice_seconds
    # Place speech on both sides of each boundary and a phrase across it.
    # The dense Russian sample tests repeated speech rather than mostly silence.
    duration=1260 if long else 95
    offsets=([5,60,180,300,420,540,598,625,720,840,960,1080,1198,1220,1240]
             if long else [2,24,46,68])
    assert all(b-a>=voice_seconds for a,b in zip(offsets,offsets[1:]))
    assert offsets[-1]+voice_seconds<=duration
    wav=root/'timeline.wav'
    with wave.open(str(wav),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        cursor=0
        for t in offsets:
            gap=t*16000-cursor
            while gap:
                n=min(gap,16000*10);f.writeframesraw(b'\x00\x00'*n);gap-=n
            f.writeframesraw(voice);cursor=t*16000+len(voice)//2
        gap=duration*16000-cursor
        while gap:
            n=min(gap,16000*10);f.writeframesraw(b'\x00\x00'*n);gap-=n
    video=root/'lecture.mp4'
    ff(['-f','lavfi','-i',f'color=white:s=320x180:r=1:d={duration}',
        '-i',str(wav),'-shortest','-c:v','libx264','-preset','ultrafast',
        '-threads','2','-c:a','aac','-b:a','48k',str(video)])
    opt=core.Options(slides=False, model=model or ('tiny' if long else 'base'),
                     language=language,device='cpu')
    data={'case':'long-whisper' if long else 'russian-whisper',
          'duration_seconds':duration,'language':language,'model':opt.model,
          'voice_seconds':voice_seconds,'speech_offsets':offsets,
          'speech_fraction':len(offsets)*voice_seconds/duration}
    try:
        # Deliberately interrupt after the first durable transcript chunk.
        # This runs through the normal isolated worker path and exercises real
        # checkpoint reuse on a subsequent invocation.
        if long:
            stop=threading.Event()
            def log(msg):
                print(msg,flush=True)
                if 'Блок 1/' in msg and 'сохранён' in msg:
                    stop.set()
            out,status,errors=measured(lambda:run_job(video,root,opt,stop,log))
            data['interrupted']=measured.stats
            assert status=='Остановлено',(status,errors)
            chunk=out/'transcript_chunks'/'000000.json'
            assert core.valid(chunk)
            old=(chunk.stat().st_mtime_ns,chunk.read_bytes())
            assert (out/'lecture.partial.srt').exists()
        out,status,errors=measured(lambda:run_job(video,root,opt))
        data['processing']=measured.stats
        assert status=='Готово',(status,errors)
        if long:
            assert old==(chunk.stat().st_mtime_ns,chunk.read_bytes())
            assert len(list((out/'transcript_chunks').glob('*.json')))==3
        assert core.valid(out/'lecture.srt') and core.valid(out/'lecture.txt')
        assert not (out/'lecture.partial.srt').exists()
        srt=(out/'lecture.srt').read_text(encoding='utf-8')
        entries=[]
        def seconds(t):
            h,m,s=t.replace(',','.').split(':')
            return int(h)*3600+int(m)*60+float(s)
        for match in re.finditer(r'(?m)^(\d+)\r?\n(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})\r?\n([^\r\n]+)',srt):
            entries.append((int(match[1]),seconds(match[2]),seconds(match[3]),match[4]))
        assert entries
        last=0
        for i,a,b,_ in entries:
            assert 0<=last<=a<b<=duration+1,(i,last,a,b)
            last=b
        assert [e[0] for e in entries]==list(range(1,len(entries)+1))
        coverage=[]
        for t in offsets:
            hits=[e for e in entries if t-2 <= (e[1]+e[2])/2 <= t+voice_seconds+2]
            coverage.append({'offset':t,'segments':len(hits),'text':' '.join(e[3] for e in hits)})
        data.update({'segments':len(entries),'coverage':coverage,
                     'covered_phrases':sum(bool(c['segments']) for c in coverage)})
        assert data['covered_phrases']==len(offsets),coverage
        if language=='ru':
            words=re.findall(r'[а-яё]+',srt.lower())
            hits=[stem for stem in ('рыб','вод','жабр','биолог','лекц')
                  if any(w.startswith(stem) for w in words)]
            data['russian_keyword_stems']=hits
            assert len(hits)>=2, (hits,srt)
        else:
            data['boundary_coverage']=[c for c in coverage if c['offset'] in (598,1198)]
            assert all(c['segments'] for c in data['boundary_coverage'])
            assert re.search(r'\b(fish|water|biology|lecture|gills)\b',srt,re.I),srt
        data['status']='pass'
    except Exception:
        data['status']='fail'
        raise
    finally:
        report(root,data)

def video_case(root):
    video=root/'30fps.mp4'
    args=[]
    for color in ('white','blue','red'):
        args+=['-f','lavfi','-i',f'color={color}:s=1920x1080:r=30:d=30']
    args+=['-f','lavfi','-i','testsrc2=s=160x120:r=30:d=90',
           '-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration=90',
           '-filter_complex_threads','2','-filter_complex',
           '[0:v][1:v][2:v]concat=n=3:v=1:a=0[slides];[slides][3:v]overlay=1760:0[v]',
           '-map','[v]','-map','4:a','-c:v','libx264','-preset','ultrafast',
           '-threads','4','-pix_fmt','yuv420p','-c:a','aac',str(video)]
    ff(args)
    data={'case':'1080p30','duration_seconds':90,'fps':30,
          'input_bytes':video.stat().st_size,'moving_inset':'160x120'}
    try:
        out,status,errors=measured(lambda:run_job(video,root,core.Options(transcript=False)))
        data['processing']=measured.stats
        assert status=='Готово',(status,errors)
        with (out/'slides.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f,delimiter=';'))
        actual=[float(r['seconds']) for r in rows]
        data['slide_times']=actual
        assert len(actual)==3 and all(abs(a-b)<=1 for a,b in zip(actual,[0,30,60])),actual
        assert abs(core.audio_duration(out/'audio.mp3',threading.Event())-90)<1
        data['status']='pass'
    except Exception:
        data['status']='fail'
        raise
    finally:
        report(root,data)

def degraded_case(root, fixture):
    # Synthetic network dropouts, noise, gain changes and frozen slides.
    clean=root/'clean.wav'
    ff(['-i',str(fixture),'-ac','1','-ar','16000','-c:a','pcm_s16le',str(clean)])
    voice=np.frombuffer(read_audio(clean),dtype='<i2').astype(np.float32)/32768
    duration=100
    rng=np.random.default_rng(42)
    signal=np.zeros(duration*16000,dtype=np.float32)
    starts=[3,25,48,74]
    for i,t in enumerate(starts):
        clip=voice.copy()
        if i==1:clip*=.18
        if i==2:
            clip*=.65
            clip[16000:24000]=0
            clip[64000:80000]=0
        if i==3:clip=np.clip(clip*3,-.45,.45)
        start=t*16000
        signal[start:start+len(clip)]=clip
    # Background noise only during the impaired section.
    signal[20*16000:65*16000]+=rng.normal(0,.008,45*16000).astype(np.float32)
    wav=root/'degraded.wav'
    with wave.open(str(wav),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes((np.clip(signal,-1,.9999)*32768).astype('<i2').tobytes())
    video=root/'degraded.mp4'
    ff(['-f','lavfi','-i','color=white:s=960x540:r=25:d=50',
        '-f','lavfi','-i','color=blue:s=960x540:r=25:d=50','-i',str(wav),
        '-filter_complex_threads','2','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]',
        '-map','[v]','-map','2:a','-c:v','libx264','-preset','ultrafast','-threads','2',
        '-c:a','aac','-b:a','32k',str(video)])
    data={'case':'degraded','duration_seconds':duration,'speech_starts':starts}
    try:
        out,status,errors=measured(lambda:run_job(video,root,core.Options(model='base',language='en')))
        data['processing']=measured.stats
        assert status=='Готово',(status,errors)
        for name in ('slides.pdf','slides.csv','audio.mp3','lecture.srt','lecture.txt'):
            assert core.valid(out/name),name
        with (out/'slides.csv').open(encoding='utf-8-sig') as f:
            times=[float(r['seconds']) for r in csv.DictReader(f,delimiter=';')]
        data['slide_times']=times
        assert times==[0.,50.],times
        srt=(out/'lecture.srt').read_text(encoding='utf-8')
        data['transcript']=srt
        data['keywords']=sorted(set(re.findall(r'\b(?:fish|water|biology|lecture|gills)\b',srt.lower())))
        assert len(data['keywords'])>=2,srt
        assert abs(core.audio_duration(out/'audio.mp3',threading.Event())-duration)<1
        data['status']='pass'
    except Exception:
        data['status']='fail'
        raise
    finally:
        report(root,data)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--case',choices=['long','ru','ru-small','video','degraded'],required=True)
    p.add_argument('--fixture',type=Path)
    args=p.parse_args()
    root=Path('extended-output').resolve();root.mkdir(exist_ok=True)
    if args.case=='video':video_case(root)
    else:
        assert args.fixture and args.fixture.is_file()
        if args.case=='degraded':degraded_case(root,args.fixture)
        else:speech_case(root,args.fixture,'ru' if args.case.startswith('ru') else 'en',args.case=='long','small' if args.case=='ru-small' else None)

if __name__=='__main__':
    main()

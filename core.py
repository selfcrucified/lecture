from __future__ import annotations
import csv, hashlib, json, math, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, traceback, wave
from dataclasses import dataclass, asdict
from pathlib import Path
from contextlib import contextmanager
from collections import deque
import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image
from glossary import whisper_hints, load_glossary, terms_for_window, correct_transcript_terms, transcript_review_flags
from slide_review import (compare_pages, dialog_text, popup_relation, suspected_occlusion,
                          local_word_dialog_box, word_save_dialog, suspected_near_duplicate, border_crop_duplicate)
from slide_detection import choose_region, smooth_region, extract_region, validate_frame_region

VERSION='1.9'
cv2.setNumThreads(2)
CHUNK=600
OVERLAP=2
RESERVE=128*1024**2
class Cancelled(Exception): pass
class NoAudio(Exception): pass

def check(stop):
    if stop.is_set(): raise Cancelled()

def stamp(t,srt=False):
    ms=max(0,int(round(t*1000))); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f'{h:02d}:{m:02d}:{s:02d}'+(f',{ms:03d}' if srt else '')

def ffmpeg(): return imageio_ffmpeg.get_ffmpeg_exe()
def worker_command(module,*args):
    if getattr(sys,'frozen',False):
        # Separate console executable avoids GUI relaunch and preserves pipes.
        return [str(Path(sys.executable).with_name('LECTURE-worker.exe')),module,*map(str,args)]
    filename='core.py' if module=='whisper' else 'ocr_runtime.py'
    return [sys.executable,'-X','utf8','-u',str(Path(__file__).with_name(filename)),*map(str,args)]
def win_kwargs(): return {'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}

def retry_io(action, timeout=30.0):
    """Retry transient Windows sharing violations without hiding persistent errors."""
    deadline=time.monotonic()+timeout
    delay=.05
    while True:
        try:return action()
        except OSError as exc:
            if os.name!='nt' or not (isinstance(exc,PermissionError) or getattr(exc,'winerror',None) in (5,32,33)) or time.monotonic()>=deadline:
                raise
            time.sleep(delay);delay=min(1.,delay*2)

def replace_retry(src,dst):
    return retry_io(lambda:src.replace(dst))

def append_log(path,text):
    with retry_io(lambda:path.open('a',encoding='utf-8')) as f:
        f.write(text)

def atomic(path,data):
    tmp=path.with_name(path.name+'.tmp')
    with retry_io(lambda:tmp.open('w',encoding='utf-8',newline='')) as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    replace_retry(tmp,path)

def save_json(path,data): atomic(path,json.dumps(data,ensure_ascii=False,separators=(',',':')))
def read_json(path): return json.loads(path.read_text(encoding='utf-8'))
def valid(p): return p.is_file() and p.stat().st_size>0

def space(path,needed=0):
    free=shutil.disk_usage(path).free
    if free<RESERVE+needed: raise OSError(f'Недостаточно места: свободно {free/1024**2:.0f} МБ; нужно не менее {(RESERVE+needed)/1024**2:.0f} МБ.')

@contextmanager
def lock(path):
    f=path.open('a+b'); f.seek(0,2)
    if f.tell()==0: f.write(b'0'); f.flush()
    f.seek(0)
    try:
        if os.name=='nt':
            import msvcrt; msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl; fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        f.close(); raise RuntimeError('Эта лекция уже обрабатывается другим процессом.')
    try: yield
    finally: f.close()

# A watchdog interrupts blocked pipe reads, not just the next progress update.
@contextmanager
def watched(cmd,stop,timeout=120,tree=False):
    with tempfile.TemporaryFile() as err:
        kwargs=win_kwargs()
        if tree and os.name!='nt':kwargs['start_new_session']=True
        p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=err,**kwargs)
        def kill():
            if p.poll() is not None:return
            try:
                if tree and os.name=='nt':
                    subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,**win_kwargs())
                elif tree:os.killpg(p.pid,signal.SIGKILL)
                else:p.kill()
            except (OSError,subprocess.TimeoutExpired):pass
            if p.poll() is None:
                try:p.kill()
                except OSError:pass
        finished=threading.Event(); last=[time.monotonic()]; stalled=[False]
        def monitor():
            while not finished.wait(.2):
                if p.poll() is not None: return
                if stop.is_set() or time.monotonic()-last[0]>timeout:
                    stalled[0]=not stop.is_set()
                    kill();return
        thread=threading.Thread(target=monitor,daemon=True); thread.start()
        def tick(): last[0]=time.monotonic(); check(stop)
        def verify():
            rc=p.wait(); check(stop)
            if stalled[0]: raise TimeoutError(f'Обработчик не выдаёт данные более {timeout} секунд.')
            if rc:
                err.seek(0,2); err.seek(max(0,err.tell()-6000)); msg=err.read().decode('utf-8','replace')
                if 'matches no streams' in msg or 'does not contain any stream' in msg: raise NoAudio('Не найдена требуемая дорожка.')
                raise RuntimeError(('Whisper: ' if tree else 'FFmpeg: ')+msg.strip())
        try: yield p,tick,verify,err
        finally:
            finished.set()
            if p.poll() is None:kill()
            p.wait(); p.stdout.close(); thread.join(1)

def ff_run(args,stop,timeout=120):
    with watched([ffmpeg(),'-hide_banner','-nostdin','-xerror',*args],stop,timeout) as (p,tick,verify,err):
        # Commands used here emit no stdout. Drain to avoid pipe deadlocks.
        while p.stdout.read(65536): tick()
        verify(); err.seek(0); return err.read().decode('utf-8','replace')

def duration_of(text):
    m=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',text)
    return int(m[1])*3600+int(m[2])*60+float(m[3]) if m else 0.

def source_info(path,stop=None):
    stop=stop or threading.Event()
    text=ff_run(['-i',str(path),'-map','0:v:0','-frames:v','1','-an','-f','null','-'],stop)
    header=text.split('Output #0',1)[-1]; line=next((s for s in header.splitlines() if 'Video:' in s),'')
    m=re.search(r'\b(\d{2,5})x(\d{2,5})\b',line)
    if not m: raise RuntimeError('Не удалось определить размер видеокадра.')
    w,h=map(int,m.groups()); return {'size':(w,h),'duration':duration_of(text),'has_audio':bool(re.search(r'Stream #.*Audio:',text.split('Output #0',1)[0]))}

def preview(path,seconds=0):
    # Bounded preview independent of the main processing pipeline.
    p=subprocess.run([ffmpeg(),'-hide_banner','-loglevel','error','-nostdin','-ss',str(max(0,seconds)),'-i',str(path),'-map','0:v:0','-frames:v','1','-vf',"scale='min(1280,iw)':-2",'-f','image2pipe','-vcodec','mjpeg','-'],capture_output=True,timeout=30,**win_kwargs())
    if p.returncode or not p.stdout: raise RuntimeError('Кадр не найден: '+p.stderr.decode('utf-8','replace')[-1000:])
    import io
    with Image.open(io.BytesIO(p.stdout)) as im:return im.convert('RGB')

@dataclass
class Options:
    interval:float=1.; sensitivity:float=.008; stable:float=2.; crop:tuple=(0.,0.,1.,1.)
    slides:bool=True; audio:bool=True; transcript:bool=True; model:str='small'; language:str|None='ru'; device:str='cpu'; max_width:int=1920
    terms:tuple=(); context:str=''; auto_glossary:bool=False; title:str=''; auto_detect:bool=True

def crop_frame(frame,crop):
    h,w=frame.shape[:2]; x1,y1,x2,y2=crop
    return frame[max(0,int(y1*h)):min(h,max(int(y2*h),int(y1*h)+1)),max(0,int(x1*w)):min(w,max(int(x2*w),int(x1*w)+1))]

def signature(frame):return cv2.GaussianBlur(cv2.resize(frame,(480,270),interpolation=cv2.INTER_AREA),(3,3),.65)
def difference(a,b):
    delta=cv2.absdiff(a,b).max(axis=2); return float(np.count_nonzero(delta>22))/delta.size

def same_slide(a,b,sensitivity,align=False):
    # Treat small crop/encoder shifts as duplicates, not genuine slide edits.
    d=difference(a,b)
    if d<sensitivity:return True
    if not align or d>.25:return False
    ga=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY).astype(np.float32)
    gb=cv2.cvtColor(b,cv2.COLOR_RGB2GRAY).astype(np.float32)
    (dx,dy),response=cv2.phaseCorrelate(ga,gb)
    if not math.isfinite(dx+dy+response) or response<.32 or max(abs(dx),abs(dy))>5.0 or max(abs(dx),abs(dy))<.35:return False
    aligned=cv2.warpAffine(b,np.float32([[1,0,-dx],[0,1,-dy]]),(b.shape[1],b.shape[0]),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    # Ignore only the newly exposed edge pixels after registration.
    pad=6
    return difference(a[pad:-pad,pad:-pad],aligned[pad:-pad,pad:-pad])<sensitivity

def sharpness(sig):return float(cv2.Laplacian(cv2.cvtColor(sig,cv2.COLOR_RGB2GRAY),cv2.CV_64F).var())

def slide_pdf(rows,path,stop=None):
    # Streaming PDF: embed existing JPEG bytes directly, no accumulated image buffers.
    stop=stop or threading.Event(); tmp=path.with_name(path.name+'.tmp'); tmp.unlink(missing_ok=True); offsets=[0]*(4+3*len(rows))
    space(path.parent,sum(p.stat().st_size for _,p in rows)+len(rows)*2048)
    with tmp.open('wb') as f:
        def put(s): f.write(s.encode('ascii') if isinstance(s,str) else s)
        def start(n): offsets[n]=f.tell(); put(f'{n} 0 obj\n')
        def end():put('\nendobj\n')
        put(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        start(1);put('<< /Type /Catalog /Pages 2 0 R >>');end()
        start(2);put(f'<< /Type /Pages /Count {len(rows)} /Kids [');
        for i in range(len(rows)):put(f'{4+3*i} 0 R ')
        put('] >>');end();start(3);put('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>');end()
        for i,(t,p) in enumerate(rows):
            check(stop)
            with Image.open(p) as im:w,h=im.size
            pw=960;ph=max(320,min(1600,32+pw*h/w));ratio=min(pw/w,(ph-32)/h);dw,dh=w*ratio,h*ratio;n=4+3*i
            start(n);put(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw} {ph:.3f}] /Resources << /Font << /F1 3 0 R >> /XObject << /Im {n+1} 0 R >> >> /Contents {n+2} 0 R >>');end()
            start(n+1);put(f'<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {p.stat().st_size} >>\nstream\n')
            with p.open('rb') as src:shutil.copyfileobj(src,f,1024*1024)
            put('\nendstream');end()
            content=f'0.09 0.11 0.14 rg 0 {ph-32:.3f} {pw} 32 re f\n1 1 1 rg BT /F1 11 Tf 12 {ph-20:.3f} Td (SLIDE {i+1:03d} / {len(rows):03d}) Tj ET\nBT /F1 11 Tf 890 {ph-20:.3f} Td ({stamp(t)}) Tj ET\nq {dw:.3f} 0 0 {dh:.3f} {(pw-dw)/2:.3f} {(ph-32-dh)/2:.3f} cm /Im Do Q\n'.encode('ascii')
            start(n+2);put(f'<< /Length {len(content)} >>\nstream\n');put(content);put('endstream');end()
        xref=f.tell();put(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n')
        for o in offsets[1:]:put(f'{o:010d} 00000 n \n')
        put(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n');f.flush();os.fsync(f.fileno())
    check(stop);replace_retry(tmp,path)

def ocr_candidate_batch(crops,out,stop,exe,langs):
    """OCR up to ten candidate regions in one Tesseract process."""
    with tempfile.TemporaryDirectory(prefix='slide-detect-',dir=out) as tmp:
        paths=[]
        for i,crop in enumerate(crops):
            check(stop);path=Path(tmp)/f'candidate_{i:02d}.jpg'
            Image.fromarray(crop).save(path,format='JPEG',quality=88)
            paths.append(path)
        if not paths:return []
        if exe=='@lecture-tesserocr':
            cmd=worker_command('ocr','--ocr-batch',*paths)
            with watched(cmd,stop,timeout=180) as (p,tick,verify,err):
                chunks=[]
                while True:
                    raw=p.stdout.read(8192)
                    if not raw:break
                    tick();chunks.append(raw)
                verify()
            result=json.loads(b''.join(chunks).decode('utf-8'))
            if not isinstance(result,list) or len(result)!=len(paths):raise RuntimeError('OCR вернул некорректный пакет результатов.')
            return [str(x) for x in result]
        return [slide_ocr(exe,langs,path,stop) for path in paths]

REGION_WINDOW=15.0
REGION_VERSION=5
SLIDE_DETECTOR_VERSION=5
REGION_SAMPLE=1.5

def slide_text_is_valid(text,confidence):
    """OCR is a second opinion, not a hard requirement for diagram-heavy slides."""
    words=re.findall(r'[^\W_]{2,}',text or '',flags=re.UNICODE)
    lines=[line for line in (text or '').splitlines() if len(re.findall(r'[^\W_]{2,}',line,flags=re.UNICODE))>=2]
    chars=sum(ch.isalnum() for ch in (text or ''))
    return (chars>=18 and len(words)>=3 and (len(lines)>=2 or confidence>=.72)) or confidence>=.84

def slide_ocr_batch(exe,langs,crops,out,stop):
    if not crops:return []
    out=Path(out).resolve()
    with tempfile.TemporaryDirectory(prefix='lecture-region-ocr-',dir=out) as tmp:
        paths=[]
        for i,crop in enumerate(crops):
            check(stop);path=Path(tmp)/f'{i:02d}.jpg'
            im=Image.fromarray(crop)
            if im.width<800:im=im.resize((800,max(1,round(im.height*800/im.width))),Image.Resampling.LANCZOS)
            im.save(path,format='JPEG',quality=90)
            paths.append(path)
        if exe=='@lecture-tesserocr':
            cmd=worker_command('ocr','--ocr-batch',*paths)
            with watched(cmd,stop,timeout=180) as (p,tick,verify,err):
                chunks=[]
                while True:
                    raw=p.stdout.read(8192)
                    if not raw:break
                    tick();chunks.append(raw)
                verify()
            texts=json.loads(b''.join(chunks).decode('utf-8'))
            if not isinstance(texts,list) or len(texts)!=len(paths):
                raise RuntimeError('Некорректный ответ пакетного OCR.')
            return [str(x) for x in texts]
        return [slide_ocr(exe,langs,path,stop) for path in paths]

def restore_region_record(item):
    return {'crop':tuple(item['crop']),'score':float(item.get('score',0.)),'motion':float(item.get('motion',0.)),'characters':int(item.get('text_chars',0)),'words':int(item.get('text_words',0)),'long_lines':int(item.get('long_lines',0)),'ui_hits':int(item.get('ui_hits',0)),'kind':item.get('kind')}

def detect_slide_regions(video,out,duration,meta,stop,progress,log):
    """Discover presentation ROIs independently in consecutive 15-second windows."""
    state_path=out/'regions.json'
    saved=read_json(state_path) if state_path.exists() else {}
    if saved.get('complete') and saved.get('version')==REGION_VERSION and saved.get('window')==REGION_WINDOW:
        log('Карта областей презентации уже готова; используем сохранённую.')
        return saved.get('regions',[])
    regions=list(saved.get('regions',[])) if saved.get('version')==REGION_VERSION and saved.get('window')==REGION_WINDOW else []
    start_block=len(regions);start=start_block*REGION_WINDOW
    if start>=duration:
        save_json(state_path,{'version':REGION_VERSION,'window':REGION_WINDOW,'sample_interval':REGION_SAMPLE,'regions':regions,'complete':True})
        return regions
    try:exe,langs=ocr_engine(stop)
    except Cancelled:raise
    except Exception as exc:
        log(f'Автоопределение слайдов: OCR недоступен ({exc}). Используй ручное выделение области.')
        return None
    if not exe:
        log('Автоопределение слайдов требует OCR. Выдели область вручную или установи Tesseract.')
        return None
    w,h=meta['size'];scale=min(960/w,540/h,1.0)
    fw=max(2,int(w*scale)//2*2);fh=max(2,int(h*scale)//2*2)
    vf=f'fps=2/3:start_time=0,scale={fw}:{fh}'
    cmd=[ffmpeg(),'-hide_banner','-loglevel','error','-nostdin','-xerror','-threads','4','-ss',str(start),'-i',str(video),'-map','0:v:0','-an','-sn','-dn','-filter_threads','2','-vf',vf,'-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-']
    size=fw*fh*3;samples_per_window=max(3,round(REGION_WINDOW/REGION_SAMPLE))
    frames=[];block_start=start;previous=None;seen=0
    if regions and regions[-1].get('crop'):
        previous=restore_region_record(regions[-1])
    def finish_window():
        nonlocal frames,block_start,previous
        check(stop);block_end=min(duration,block_start+REGION_WINDOW)
        if len(frames)>=3:
            def ocr_candidates(crops):
                try:return slide_ocr_batch(exe,langs,crops,out,stop)
                except Cancelled:raise
                except Exception as exc:
                    log(f'Пакетный OCR для окна {stamp(block_start)} не завершился: {exc}')
                    return ['']*len(crops)
            found=choose_region(frames,ocr_candidates)
            found=smooth_region(previous,found)
        else:found=None
        if found:
            crop=[round(float(v),5) for v in found['crop']]
            item={'start':round(block_start,3),'end':round(block_end,3),'crop':crop,'score':round(float(found['score']),3),'motion':round(float(found['motion']),4),'text_chars':int(found['characters']),'text_words':int(found['words']),'long_lines':int(found.get('long_lines',0)),'ui_hits':int(found.get('ui_hits',0)),'kind':found.get('kind','dark')}
            previous=found
            log(f'Область презентации {stamp(block_start)}–{stamp(block_end)}: x={crop[0]:.2f}, y={crop[1]:.2f}, x2={crop[2]:.2f}, y2={crop[3]:.2f}; OCR {item["text_chars"]} знаков; UI-маркеров {item["ui_hits"]}.')
        else:
            item={'start':round(block_start,3),'end':round(block_end,3),'crop':None,'score':0.}
            previous=None
            log(f'Презентационная область не найдена: {stamp(block_start)}–{stamp(block_end)}.')
        regions.append(item)
        save_json(state_path,{'version':REGION_VERSION,'window':REGION_WINDOW,'sample_interval':REGION_SAMPLE,'regions':regions,'complete':False})
        progress(min(.25,.25*block_end/duration) if duration else None,f'Поиск презентации · {stamp(block_end)}')
        block_start=block_end;frames=[]
    with watched(cmd,stop,timeout=180) as (p,tick,verify,err):
        while True:
            check(stop);raw=p.stdout.read(size)
            if not raw:break
            tick()
            if len(raw)!=size:raise RuntimeError('Неполный кадр при анализе расположения презентации.')
            frames.append(np.frombuffer(raw,dtype=np.uint8).reshape(fh,fw,3).copy());seen+=1
            if len(frames)>=samples_per_window:finish_window()
        verify()
    if frames:finish_window()
    if not seen and duration>0:raise RuntimeError('Не удалось прочитать кадры для поиска презентации.')
    save_json(state_path,{'version':REGION_VERSION,'window':REGION_WINDOW,'sample_interval':REGION_SAMPLE,'regions':regions,'complete':True})
    log(f'Анализ расположения завершён: найдено областей в {sum(bool(r.get("crop")) for r in regions)}/{len(regions)} временных блоках.')
    return regions

def review_slide_candidates(rows,out,stop,progress,log):
    """A second, conservative OCR/visual review of automatically extracted
    pages. Audit the removed timecodes and reuse checked OCR for auto glossary.
    Do not delete files before the caller checkpoints the selected rows."""
    report=out/'slide_review.json'
    if report.exists():
        saved=read_json(report)
        names=set(saved.get('kept',[]))
        if names.issubset({p.name for _,p in rows}):
            return [(t,p) for t,p in rows if p.name in names]
    exe,langs=ocr_engine(stop)
    if not exe:return rows
    cache_path=out/'slide_review_ocr.json'
    cache=read_json(cache_path) if cache_path.exists() else {}
    kept=[];items=[];removed=[];suspects=[];near_duplicates=[];previous=None;failures=0
    for i,(t,p) in enumerate(rows):
        check(stop);progress(None,f'Контроль слайдов · {i+1}/{len(rows)}')
        text=cache.get(p.name)
        if text is None:
            try:text=slide_ocr(exe,langs,p,stop)
            except Cancelled:raise
            except Exception as exc:
                failures+=1;log(f'Контроль слайда {i+1}: OCR недоступен ({exc})');text=''
            cache[p.name]=text
            if i%10==0:save_json(cache_path,cache)
        if dialog_text(text):
            removed.append({'file':p.name,'seconds':t,'reason':'explicit interface dialog'})
            continue
        with Image.open(p) as im: sig=signature(np.array(im.convert('RGB')))
        reason=(popup_relation(previous[1],sig,previous[2],text) or compare_pages(previous[1],sig,previous[2],text)) if previous is not None else None
        if reason:
            removed.append({'file':p.name,'seconds':t,'reason':reason,'duplicate_of':previous[0].name})
            continue
        if previous is not None and suspected_occlusion(previous[1],sig,previous[2],text):
            # A tiny change in crop may stretch the signature and mimic a
            # local occlusion. Check unscaled originals before flagging it.
            with Image.open(previous[0]) as prior, Image.open(p) as current:
                if prior.size!=current.size and max(abs(a-b) for a,b in zip(prior.size,current.size))<=8:
                    reason=border_crop_duplicate(np.array(prior.convert('RGB')),np.array(current.convert('RGB')),previous[2],text)
                    if reason:
                        removed.append({'file':p.name,'seconds':t,'reason':reason,'duplicate_of':previous[0].name})
                        continue
            box=local_word_dialog_box(previous[1],sig,previous[2],text)
            if box is not None and not word_save_dialog(previous[2]):
                try:
                    x,y,w,h=box
                    sh,sw=sig.shape[:2]
                    with Image.open(p) as original, tempfile.TemporaryDirectory(prefix='lecture-popup-') as tmp:
                        ow,oh=original.size
                        crop=original.crop((max(0,round((x-3)*ow/sw)),max(0,round((y-3)*oh/sh)),
                                            min(ow,round((x+w+3)*ow/sw)),min(oh,round((y+h+3)*oh/sh))))
                        crop=crop.resize((crop.width*2,crop.height*2))
                        path=Path(tmp)/'popup.png';crop.save(path)
                        local=slide_ocr(exe,langs,path,stop)
                    if word_save_dialog(local):
                        removed.append({'file':p.name,'seconds':t,'reason':'Word save dialog over matching page','duplicate_of':previous[0].name})
                        continue
                except Cancelled:raise
                except Exception as exc:
                    failures+=1;log(f'Контроль окна слайда {i+1}: OCR недоступен ({exc})')
            suspects.append({'file':p.name,'seconds':t,'reason':'unrecognized local occlusion; retained for review'})
        if previous is not None and suspected_near_duplicate(previous[1],sig,previous[2],text):
            near_duplicates.append({'file':p.name,'seconds':t,'compared_to':previous[0].name,'reason':'near-identical page; retained because dedup criteria did not pass'})
        kept.append((t,p));items.append({'file':p.name,'seconds':t,'text':text})
        previous=(p,sig,text)
    check(stop)
    save_json(out/'slide_text.json',{'complete':True,'slides':items})
    save_json(report,{'version':1,'original_count':len(rows),'kept':[p.name for _,p in kept],'removed':removed,'suspected_occlusions':suspects,'suspected_duplicates':near_duplicates,'ocr_failures':failures})
    cache_path.unlink(missing_ok=True)
    log(f'Контроль слайдов: {len(kept)} из {len(rows)} сохранено, {len(removed)} дублей/окон исключено.')
    return kept

def extract_slides(video,out,opt,duration,stop,progress,log,meta=None):
    folder=out/'slides';folder.mkdir(exist_ok=True);state=out/'slide_state.json'
    saved=read_json(state) if state.exists() else {'rows':[],'next':0.,'done':False,'regions':{},'detector_version':SLIDE_DETECTOR_VERSION}
    if opt.auto_detect and saved.get('detector_version')!=SLIDE_DETECTOR_VERSION:
        log('Обновлён алгоритм поиска презентации; старые слайды будут извлечены заново.')
        for old_slide in folder.glob('*.jpg'):
            old_slide.unlink(missing_ok=True)
        saved={'rows':[],'next':0.,'done':False,'regions':{},'detector_version':SLIDE_DETECTOR_VERSION}
    rows=[(t,folder/name) for t,name in saved.get('rows',[])]
    slide_regions=dict(saved.get('regions',{}))
    if any(not valid(p) for _,p in rows):raise RuntimeError('Сохранённый слайд отсутствует; удали slide_state.json и запусти повторно.')
    anchor=None;candidate=None
    if rows:
        with Image.open(rows[-1][1]) as im:anchor=signature(np.array(im.convert('RGB')))
    if opt.auto_detect and not saved.get('done'):
        meta=meta or source_info(video,stop)
        region_map=detect_slide_regions(video,out,duration,meta,stop,progress,log) or []
    else:region_map=[]
    def checkpoint(next_time,done=False):
        save_json(state,{'rows':[(t,p.name) for t,p in rows],'regions':slide_regions,'next':next_time,'done':done,'detector_version':SLIDE_DETECTOR_VERSION})
    def commit(c):
        nonlocal anchor
        t,sig,frame,quality,count,roi,confidence,source=c
        space(out)
        p=folder/f'{len(rows)+1:05d}_{stamp(t).replace(":","-")}.jpg';tmp=p.with_suffix('.tmp')
        Image.fromarray(frame).save(tmp,format='JPEG',quality=94,subsampling=0);replace_retry(tmp,p)
        rows.append((t,p));slide_regions[p.name]={'roi':[round(float(v),5) for v in roi],'confidence':round(float(confidence),3),'source':source}
        anchor=sig
        log(f'Слайд {len(rows):03d} · {stamp(t)} · {source} · область {slide_regions[p.name]["roi"]}')
    if not saved.get('done'):
        start=float(saved.get('next',0.));meta=meta or source_info(video,stop);w,h=meta['size']
        w2=min(w,opt.max_width) if opt.max_width else w;h2=max(2,round(h*w2/w/2)*2);w2=max(2,w2//2*2)
        if w2*h2>40_000_000:raise RuntimeError('Кадр слишком велик; выбери 1920 или 1280 px.')
        if start:log(f'Продолжение извлечения слайдов с {stamp(start)}')
        nstable=max(1,math.ceil(opt.stable/opt.interval));vf=f'fps=1/{opt.interval:g}:start_time=0:round=near,scale={w2}:{h2}'
        cmd=[ffmpeg(),'-hide_banner','-loglevel','error','-nostdin','-xerror','-threads','4','-ss',str(start),'-i',str(video),'-map','0:v:0','-an','-sn','-dn','-filter_threads','2','-vf',vf,'-pix_fmt','rgb24','-c:v','rawvideo','-threads','1','-f','rawvideo','-']
        size=w2*h2*3;seen=0;i=0;last_checkpoint=start
        has_regions=(not opt.auto_detect) or any(r.get('crop') for r in region_map)
        if has_regions:
            with watched(cmd,stop) as (p,tick,verify,err):
                while True:
                    check(stop);raw=p.stdout.read(size)
                    if not raw:break
                    tick()
                    if len(raw)!=size:raise RuntimeError('Неполный видеокадр; возможно, видео повреждено.')
                    t=start+i*opt.interval;full=np.frombuffer(raw,dtype=np.uint8).reshape(h2,w2,3)
                    if opt.auto_detect:
                        idx=min(len(region_map)-1,int(t//REGION_WINDOW)) if region_map else -1
                        roi=region_map[idx].get('crop') if idx>=0 else None
                        confidence=float(region_map[idx].get('score',0.)) if idx>=0 else 0.
                        source='automatic'
                        if roi is not None:
                            roi=validate_frame_region(full,tuple(roi),region_map[idx].get('kind','dark'))
                    else:
                        roi=opt.crop;confidence=1.;source='manual'
                    if roi is None:
                        candidate=None
                    else:
                        frame=crop_frame(full,tuple(roi));sig=signature(frame);q=sharpness(sig);seen+=1
                        if anchor is not None and same_slide(anchor,sig,opt.sensitivity,opt.auto_detect):
                            candidate=None
                        elif candidate is None or not same_slide(candidate[1],sig,max(.008,opt.sensitivity*.8),opt.auto_detect):
                            candidate=[t,sig,frame.copy(),q,1,tuple(roi),confidence,source]
                        else:
                            candidate[4]+=1
                            if q>candidate[3]:
                                candidate[1:4]=[sig,frame.copy(),q]
                                candidate[5:8]=[tuple(roi),confidence,source]
                        if candidate is not None and candidate[4]>=nstable:
                            commit(candidate);candidate=None;checkpoint(t+opt.interval);last_checkpoint=t
                    if i%3==0:
                        msg=f'Поиск слайдов · {stamp(t)} · найдено {len(rows)}'
                        progress(min(.99,(.25+.74*t/duration) if opt.auto_detect else t/duration) if duration else None,msg)
                    if candidate is None and t-last_checkpoint>=60:
                        checkpoint(t+opt.interval);last_checkpoint=t
                    i+=1
                verify()
        if candidate is not None and candidate[4]>=max(1,nstable-1):commit(candidate)
        if not rows:log('Презентация не обнаружена. Кадры преподавателя и интерфейса не добавлены.')
        checkpoint(start+i*opt.interval,True)
    if opt.auto_detect and rows:
        rows=review_slide_candidates(rows,out,stop,progress,log)
        slide_regions={p.name:slide_regions[p.name] for _,p in rows if p.name in slide_regions}
        checkpoint(duration,True)
    known={p.name for _,p in rows}
    for p in folder.glob('*.jpg'):
        if p.name not in known:p.unlink()
    tmp=out/'slides.csv.tmp'
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f,delimiter=';')
        wr.writerow(['slide','time','seconds','file','x','y','width','height','confidence','source'])
        for i,(t,p) in enumerate(rows,1):
            item=slide_regions.get(p.name,{})
            x,y,x2,y2=item.get('roi',(0,0,1,1))
            wr.writerow([i,stamp(t),round(t,3),p.name,x,y,round(x2-x,5),round(y2-y,5),item.get('confidence',0),item.get('source','legacy')])
    replace_retry(tmp,out/'slides.csv');check(stop)
    if rows:
        progress(None,'Сборка PDF');slide_pdf(rows,out/'slides.pdf',stop)
    else:slide_pdf([],out/'slides.pdf',stop)
    progress(1,'Слайды готовы' if rows else 'Презентация не обнаружена');return rows

def extract_audio(video,out,duration,stop,progress):
    dest=out/'audio.mp3';partial=out/'audio.partial.mp3';partial.unlink(missing_ok=True);space(out,int(duration*8500))
    cmd=[ffmpeg(),'-hide_banner','-nostdin','-xerror','-y','-i',str(video),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','libmp3lame','-b:a','64k','-progress','pipe:1','-nostats',str(partial)]
    try:
        with watched(cmd,stop) as (p,tick,verify,err):
            for raw in p.stdout:
                tick();line=raw.decode('utf-8','replace')
                if line.startswith('out_time_us='):
                    try:t=int(line.split('=')[1])/1e6
                    except ValueError:continue
                    progress(min(.99,max(0,t/duration)) if duration else None,f'Аудио · {stamp(t)}');space(out)
            verify()
        if not valid(partial):raise NoAudio('Аудиодорожка пуста.')
        replace_retry(partial,dest)
    finally:
        partial.unlink(missing_ok=True)
    progress(1,'Аудио готово');return dest

def audio_duration(audio,stop):
    # Probe a single audio frame, not a full decode.
    text=ff_run(['-i',str(audio),'-map','0:a:0','-frames:a','1','-f','null','-'],stop)
    d=duration_of(text)
    if d<=0:raise RuntimeError('Не удалось определить длительность MP3.')
    return d

def whisper_samples(wav):
    """Read the mono 16 kHz PCM produced by FFmpeg without PyAV."""
    with wave.open(str(wav), 'rb') as wf:
        if (wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getcomptype()) != (1, 2, 16000, 'NONE'):
            raise ValueError('Ожидался WAV: mono, PCM 16 bit, 16000 Hz.')
        frames=wf.getnframes()
        raw=wf.readframes(frames)
        if len(raw)!=frames*2:
            raise ValueError('Аудиоблок WAV повреждён или обрезан.')
    samples=np.frombuffer(raw,dtype='<i2').astype(np.float32)
    samples *= np.float32(1.0/32768)
    return samples

def recognize_segments(model,samples,language,stop,log,hints=None):
    options=dict(language=language,beam_size=5,condition_on_previous_text=False,word_timestamps=True)
    segments,_=model.transcribe(samples,vad_filter=True,**options,**(hints or {}))
    found=False
    for seg in segments:
        check(stop)
        if seg.text.strip():
            found=True
            yield seg
    if found:return
    # Retry only non-silent blocks. A VAD false negative must not silently
    # discard the whole recording. Whisper's own no-speech filter stays on.
    active=False
    for i in range(0,len(samples),4000):
        check(stop)
        block=samples[i:i+4000]
        if len(block) and float(np.dot(block,block))/len(block) >= 0.003**2:
            active=True;break
    if not active:return
    log('Фильтр VAD не нашёл речь в звуковом блоке; повтор без VAD.')
    segments,_=model.transcribe(samples,vad_filter=False,**options)
    for seg in segments:
        check(stop)
        if seg.text.strip():yield seg

def segment_rows(seg,offset,lo,hi,total):
    """Keep words in their owning chunk and split subtitles across long pauses."""
    def row(a,b,text):
        a=max(0.,min(total,a));b=max(a,min(total,b))
        return [a,b,text.strip()]
    words=getattr(seg,'words',None)
    if not words or any(w.start is None or w.end is None or not math.isfinite(w.start) or not math.isfinite(w.end) or w.end<w.start for w in words):
        a=offset+float(seg.start);b=offset+float(seg.end)
        return [row(a,b,seg.text)] if seg.text.strip() and lo<=(a+b)/2<hi else []
    rows=[];group=[]
    def flush():
        if group:
            text=''.join(w[2] for w in group).strip()
            if text:rows.append(row(group[0][0],max(w[1] for w in group),text))
            group.clear()
    for w in words:
        a=offset+float(w.start);b=offset+float(w.end)
        if not lo<=(a+b)/2<hi:
            flush();continue
        if group and (a-group[-1][1]>1.2 or b-group[0][0]>12):
            flush()
        group.append((a,b,w.word))
    flush()
    return rows

def recover_speech_gaps(model,samples,rows,offset,lo,hi,total,language,stop,log):
    """Retry long uncovered active audio spans without discarding existing rows."""
    rate=16000
    sr=sorted(rows,key=lambda x:(x[0],x[1]))
    end_of_audio=min(hi,offset+len(samples)/rate,total)
    beginning=max(lo,offset)
    gaps=[];cursor=beginning
    for a,b,_ in sr:
        a=max(beginning,a);b=min(end_of_audio,b)
        if a-cursor>=8.0:gaps.append((cursor,a))
        cursor=max(cursor,b)
    if end_of_audio-cursor>=8.0:gaps.append((cursor,end_of_audio))
    if not gaps:return sr
    def active(a,b):
        clip=samples[max(0,round((a-offset)*rate)):min(len(samples),round((b-offset)*rate))]
        block=rate//4;n=len(clip)//block
        if not n:return 0.,0.
        frames=clip[:n*block].reshape(n,block)
        rms=np.sqrt(np.mean(frames*frames,axis=1))
        count=int(np.count_nonzero(rms>=.009))
        return count*.25,count/n
    attempts=[]
    for a,b in gaps:
        # Keep recovery windows small and respect chunk ownership. The original
        # segment list is never replaced by a second, possibly worse transcript.
        t=a
        while t<b:
            e=min(b,t+35.)
            secs,ratio=active(t,e)
            if secs>=2.0 and ratio>=.25:attempts.append((ratio,secs,t,e))
            t=e
    # Guard processing cost on noisy recordings; strongest evidence first.
    attempts=sorted(sorted(attempts,reverse=True)[:12],key=lambda item:item[2])
    recovered=[]
    for ratio,secs,a,b in attempts:
        check(stop)
        log(f'Повтор распознавания пропуска {stamp(a)}–{stamp(b)} ({secs:.1f} с активного звука)')
        before=len(recovered)
        # Exact gap first: neighboring speech can confuse Whisper's no-speech
        # probability on the entire decoding window. Retry padded only when necessary.
        for pad in (0.,.65):
            clip_a=max(offset,a-pad);clip_b=min(offset+len(samples)/rate,b+pad)
            pcm=samples[round((clip_a-offset)*rate):round((clip_b-offset)*rate)]
            if not len(pcm):continue
            for seg in recognize_segments(model,pcm,language,stop,log):
                lp=float(getattr(seg,'avg_logprob',-1.))
                ns=float(getattr(seg,'no_speech_prob',1.))
                if lp<-.85 or (ns>.85 and lp<-.35):continue
                for x,y,text in segment_rows(seg,clip_a,a,b,total):
                    x=max(x,a);y=min(y,b)
                    if y-x<.12 or not text.strip():continue
                    if len(re.findall(r'[^\W_]{2,}',text,flags=re.UNICODE))<2 and lp<-.40:continue
                    recovered.append([x,y,text])
            if len(recovered)>before or ratio<.45:break
    if not recovered:return sr
    log(f'Восстановлено дополнительных фрагментов речи: {len(recovered)}')
    return sorted(sr+recovered,key=lambda x:(x[0],x[1]))


def ocr_engine(stop):
    check(stop)
    runtime=Path(__file__).with_name('ocr_runtime.py')
    if (getattr(sys,'frozen',False) or runtime.is_file()) and (runtime.parent/'.ocr'/'tessdata').is_dir():
        try:
            p=subprocess.run(worker_command('ocr','--check'),capture_output=True,timeout=15,**win_kwargs())
            check(stop)
            if p.returncode==0:return '@lecture-tesserocr','rus+eng'
        except (OSError,subprocess.TimeoutExpired):pass
    exe=shutil.which('tesseract')
    if not exe and os.name=='nt':
        for base in (os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA'),os.environ.get('ProgramFiles(x86)')):
            if base:
                for relative in ('Tesseract-OCR/tesseract.exe','Programs/Tesseract-OCR/tesseract.exe'):
                    p=Path(base)/relative
                    if p.is_file():exe=str(p);break
            if exe:break
    if not exe:return None,None
    try:
        p=subprocess.run([exe,'--list-langs'],capture_output=True,timeout=10,**win_kwargs())
        check(stop)
        langs=p.stdout.decode('utf-8','replace').split()
        available=[lang for lang in ('rus','eng') if lang in langs]
        return (exe,'+'.join(available)) if p.returncode==0 and available else (None,None)
    except (OSError,subprocess.TimeoutExpired):return None,None

def slide_ocr(exe,langs,path,stop):
    cmd=(worker_command('ocr','--ocr',path) if exe=='@lecture-tesserocr' else [exe,str(path),'stdout','-l',langs,'--psm','11'])
    with watched(cmd,stop,timeout=30) as (p,tick,verify,err):
        # Bound retained text; drain stdout to avoid blocking Tesseract.
        chunks=[];size=0
        while True:
            raw=p.stdout.read(4096)
            if not raw:break
            tick()
            if size<24000:chunks.append(raw[:24000-size]);size+=len(raw[:24000-size])
        verify()
    return b''.join(chunks).decode('utf-8','replace').strip()

def automatic_glossary(out,opt,stop,progress,log):
    path=out/'slide_text.json'
    if path.exists():
        saved=read_json(path)
        if saved.get('complete'):
            log('Текст слайдов уже обработан; используем сохранённые результаты.')
            return saved['slides']
    else:saved={'complete':False,'slides':[]}
    csv_path=out/'slides.csv'
    if not csv_path.is_file():
        log('Автословарь: слайды недоступны; подбор по названию и контексту.')
        return []
    exe,langs=ocr_engine(stop)
    if not exe:
        log('Автословарь: Tesseract или языковые данные не найдены; подбор по названию и контексту.')
        return []
    if 'rus' not in langs:log('Автословарь: нет русского пакета Tesseract (rus); доступен только английский OCR.')
    with csv_path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f,delimiter=';'))
    old={r['file']:r for r in saved['slides']}
    result=[];failed=0
    for i,row in enumerate(rows):
        check(stop);name=row['file'];t=float(row['seconds'])
        if name in old:item=old[name]
        else:
            progress(None,f'Распознавание текста слайдов · {i+1}/{len(rows)}')
            try:
                text=slide_ocr(exe,langs,out/'slides'/Path(name).name,stop)
                item={'file':name,'seconds':t,'text':text}
            except Cancelled:raise
            except Exception as exc:
                failed+=1;log(f'OCR слайда {i+1}: {exc}');item={'file':name,'seconds':t,'text':''}
        result.append(item)
        # Save after each slide so that cancellation does not discard work.
        if name not in old:
            save_json(path,{'complete':False,'slides':result+list(r for k,r in old.items() if k not in {x['file'] for x in result})})
    check(stop);save_json(path,{'complete':True,'slides':result})
    log(f'Автословарь: текст получен с {sum(bool(r["text"]) for r in result)}/{len(rows)} слайдов; ошибок OCR: {failed}.')
    return result

def glossary_plan(out,opt,total,stop,log):
    # Freeze the candidate plan for this run; resuming uses identical hints.
    path=out/'glossary_plan.json'
    if path.exists():return read_json(path)
    check(stop)
    try:catalogue=load_glossary()
    except (OSError,ValueError) as exc:
        log(f'Автословарь: база недоступна ({exc}); используются собственные термины.');catalogue={}
    slide_path=out/'slide_text.json';slides=[]
    if slide_path.exists():
        try:slides=sorted((float(r['seconds']),r['text']) for r in read_json(slide_path)['slides'])
        except (OSError,ValueError,KeyError,TypeError) as exc:log(f'Автословарь: текст слайдов недоступен ({exc}).')
    plan=[]
    for i in range(math.ceil(total/CHUNK)):
        check(stop)
        plan.append(terms_for_window(catalogue,opt.terms,opt.title+' '+opt.context,slides,max(0,i*CHUNK-OVERLAP),min(total,(i+1)*CHUNK+OVERLAP)))
    save_json(path,plan)
    return plan

def transcribe(audio,out,opt,duration,stop,progress,log):
    total=audio_duration(audio,stop);chunks=out/'transcript_chunks';chunks.mkdir(exist_ok=True);n=math.ceil(total/CHUNK)
    plan=glossary_plan(out,opt,total,stop,log) if opt.auto_glossary else None
    def chunk_path(i):return chunks/f'{i:06d}.json'
    def merge(final=False):
        srt=out/('lecture.srt' if final else 'lecture.partial.srt');txt=out/('lecture.txt' if final else 'lecture.partial.txt');a=srt.with_suffix(srt.suffix+'.tmp');b=txt.with_suffix(txt.suffix+'.tmp');count=0;last=0.
        with a.open('w',encoding='utf-8') as sf,b.open('w',encoding='utf-8') as tf:
            def raw_rows():
                for i in range(n):
                    if not chunk_path(i).exists():break
                    yield from read_json(chunk_path(i))
            source_rows=raw_rows()
            if final and opt.auto_glossary and opt.language in ('ru',None):
                slides=[]
                if (out/'slide_text.json').is_file():
                    try:slides=[(r['seconds'],r['text']) for r in read_json(out/'slide_text.json')['slides']]
                    except (OSError,ValueError,KeyError,TypeError):pass
                source_rows,corrections=correct_transcript_terms(source_rows,slides)
                flags=transcript_review_flags(source_rows,opt.language)
                save_json(out/'term_corrections.json',{'version':1,'changes':corrections,'review_flags':flags})
                if flags:log(f'Контроль расшифровки: {len(flags)} подозрительных фрагментов сохранены для проверки.')
                if corrections:log(f'Контекстная коррекция терминов: {len(corrections)} подтверждённых замен (исходные блоки сохранены).')
            for start,end,text in source_rows:
                start=max(last,start);end=min(total,max(start+.001,end))
                if end<=start:continue
                count+=1;last=end;sf.write(f'{count}\n{stamp(start,True)} --> {stamp(end,True)}\n{text}\n\n');tf.write(f'[{stamp(start)}] {text}\n')
            sf.flush();tf.flush();os.fsync(sf.fileno());os.fsync(tf.fileno())
        replace_retry(a,srt);replace_retry(b,txt);return count
    model=None;device=opt.device
    def load():
        from faster_whisper import WhisperModel
        check(stop);progress(None,'Загрузка модели Whisper (первый запуск требует интернет)');log(f'Whisper: {opt.model} / {device}')
        loaded=WhisperModel(opt.model,device=device,compute_type='float16' if device=='cuda' else 'int8',cpu_threads=max(1,min(8,(os.cpu_count() or 4)-1)))
        return loaded
    def recognize(wav,i,start,end):
        hints=whisper_hints(model,plan[i] if plan is not None and i<len(plan) else opt.terms,opt.context)
        if hints:log(f'Подсказки блока {i+1}: '+hints.get('hotwords','')+' '+hints.get('initial_prompt',''))
        samples=whisper_samples(wav)
        segments=recognize_segments(model,samples,opt.language,stop,log,hints)
        result=[];lo=i*CHUNK;hi=min(total,(i+1)*CHUNK)
        for seg in segments:
            check(stop);b=start+float(seg.end)
            result.extend(segment_rows(seg,start,lo,hi,total))
            progress(min(.99,max(0,b/total)),f'Распознавание · {stamp(b)} · блок {i+1}/{n}')
        return recover_speech_gaps(model,samples,result,start,lo,hi,total,opt.language,stop,log)
    wav=chunks/'working.wav'
    try:
        for i in range(n):
            check(stop)
            if chunk_path(i).exists():log(f'Блок {i+1}/{n} уже готов');continue
            start=max(0,i*CHUNK-OVERLAP);end=min(total,(i+1)*CHUNK+OVERLAP);space(out,int((end-start)*32000)+1024**2)
            ff_run(['-y','-ss',str(start),'-i',str(audio),'-t',str(end-start),'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],stop)
            with wave.open(str(wav)) as wf:frames=wf.getnframes()
            if frames==0:result=[]
            else:
                try:
                    if model is None:model=load()
                    check(stop);result=recognize(wav,i,start,end)
                except Cancelled:raise
                except Exception as exc:
                    if device!='cuda':raise
                    log(f'Ошибка GPU: {exc}. Продолжаем на CPU.');model=None;device='cpu';model=load();result=recognize(wav,i,start,end)
            check(stop);save_json(chunk_path(i),result);wav.unlink(missing_ok=True);merge();log(f'Блок {i+1}/{n} сохранён');progress((i+1)/n,f'Блок {i+1}/{n} готов')
        count=merge(True)
        for p in (out/'lecture.partial.srt',out/'lecture.partial.txt'):p.unlink(missing_ok=True)
        if not count:log('Предупреждение: речь не обнаружена.')
        progress(1,'Расшифровка готова');return count
    finally:wav.unlink(missing_ok=True)

def process(video,root,opt,stop,progress,log,isolate=True):
    video=Path(video).resolve();root=Path(root).resolve();check(stop)
    if not valid(video):raise ValueError('Исходный файл отсутствует или пуст.')
    if not (opt.slides or opt.audio or opt.transcript):raise ValueError('Не выбран ни один результат.')
    if not (.1<=opt.interval<=60 and 0<opt.sensitivity<1 and 0<opt.stable<=60 and len(opt.crop)==4 and 0<=opt.crop[0]<opt.crop[2]<=1 and 0<=opt.crop[1]<opt.crop[3]<=1):raise ValueError('Некорректные настройки.')
    root.mkdir(parents=True,exist_ok=True);space(root)
    stat=video.stat();identity={'path':str(video),'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'options':asdict(opt),'version':VERSION}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:12]
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',video.stem).strip(' .')[:60] or 'lecture';out=root/f'{name}_{key}';out.mkdir(exist_ok=True)
    with lock(out/'job.lock'):
        return _process(video,out,opt,stop,progress,log,identity,isolate)

def _process(video,out,opt,stop,progress,log,identity,isolate):
    errors=[];slides=segments=0;cancelled=False;state_path=out/'job.json';state=read_json(state_path) if state_path.exists() else {'identity':identity,'stages':{}};stages_done=state['stages'];save_json(state_path,state)
    def mark(stage,value):stages_done[stage]=value;save_json(state_path,state)
    def emit(s):
        try:append_log(out/'processing.log',f'{time.strftime("%H:%M:%S")} {s}\n')
        except OSError as exc:log(f'Log write failed: {exc}')
        log(s)
    emit(f'LECTURE. {VERSION} · {video}');emit(f'Результаты: {out}')
    try:
        check(stop);progress(None,'Проверка исходного файла');meta=source_info(video,stop);duration=meta['duration'];emit(f'Длительность: {stamp(duration)}; кадр: {meta["size"]}')
        total=int(opt.slides)+int(opt.audio or opt.transcript)+int(opt.transcript);idx=0
        def update(f,msg):progress(None if f is None else (idx+f)/total,msg)
        def failure(title,exc):errors.append(f'{title}: {exc}');emit(errors[-1]);emit(traceback.format_exc())
        if opt.slides:
            try:
                if 'slides' in stages_done and valid(out/'slides.pdf') and valid(out/'slides.csv'):
                    slides=stages_done['slides'];emit('Слайды уже готовы; пропускаем.')
                else:slides=len(extract_slides(video,out,opt,duration,stop,update,emit,meta));mark('slides',slides)
            except Cancelled:raise
            except Exception as exc:failure('Слайды',exc)
            idx+=1
        audio=out/'audio.mp3';transcript_ready='transcript' in stages_done and (out/'lecture.srt').is_file() and (out/'lecture.txt').is_file()
        if opt.audio or opt.transcript:
            try:
                check(stop)
                if 'audio' in stages_done and valid(audio):emit('Аудио уже готово; пропускаем.')
                elif transcript_ready and not opt.audio:pass
                elif not meta['has_audio']:raise NoAudio('В видео нет аудиодорожки.')
                else:extract_audio(video,out,duration,stop,update);mark('audio',True)
            except Cancelled:raise
            except Exception as exc:failure('Аудио',exc)
            idx+=1
        if opt.transcript:
            check(stop)
            if transcript_ready:segments=stages_done['transcript'];emit('Расшифровка уже готова; пропускаем.')
            elif valid(audio) and 'audio' in stages_done:
                try:
                    if opt.auto_glossary and not (out/'glossary_plan.json').exists():
                        try:automatic_glossary(out,opt,stop,update,emit)
                        except Cancelled:raise
                        except Exception as exc:emit(f'Автословарь: OCR недоступен ({exc}); продолжаем распознавание.')
                    segments=(transcribe_isolated if isolate else transcribe)(audio,out,opt,duration,stop,update,emit);mark('transcript',segments)
                except Cancelled:raise
                except Exception as exc:failure('Распознавание',exc)
            else:errors.append('SRT: нет извлечённой аудиодорожки.')
            if not opt.audio and 'transcript' in stages_done:audio.unlink(missing_ok=True)
        now=video.stat()
        if now.st_size!=identity['size'] or now.st_mtime_ns!=identity['mtime_ns']:errors.append('Исходник изменился во время обработки; повтори обработку исходного файла.')
    except Cancelled:cancelled=True;emit('Остановлено. Готовые этапы и контрольные точки сохранены.')
    except Exception as exc:errors.append(str(exc));emit(traceback.format_exc())
    status='Остановлено' if cancelled else 'Завершено с ошибками' if errors else 'Готово';emit(f'{status}. Слайдов: {slides}; сегментов речи: {segments}.')
    atomic(out/'result.txt',f'{status}\nИсходник: {video}\nСлайдов: {slides}\nСегментов SRT: {segments}\n\n'+'\n'.join(errors))
    if not cancelled:progress(1,status)
    return out,status,errors


def quick_test(video,root,opt,stop,progress,log):
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True);space(root)
    log('Тест первых 30 секунд. Исходный файл не изменяется.')
    progress(None,'Подготовка короткого тестового видео')
    with tempfile.TemporaryDirectory(prefix='lecture-test-',dir=root) as tmp:
        sample=Path(tmp)/'test_30s.mkv'
        ff_run(['-y','-i',str(video),'-t','30','-map','0:v:0','-map','0:a:0?','-c','copy',str(sample)],stop)
        return process(sample,root/'_TEST',opt,stop,progress,log)


def transcribe_isolated(audio,out,opt,duration,stop,progress,log):
    # A native Whisper crash cannot kill Tk or the parent processing job.
    cmd=worker_command('whisper','--whisper-worker',audio,out,json.dumps(asdict(opt),ensure_ascii=False),duration)
    count=None
    with watched(cmd,stop,timeout=900,tree=True) as (p,tick,verify,err):
        for raw in p.stdout:
            tick()
            try:event=json.loads(raw.decode('utf-8','replace'))
            except (ValueError,UnicodeError):continue
            if event[0]=='progress':progress(event[1],event[2])
            elif event[0]=='log':log(event[1])
            elif event[0]=='done':count=int(event[1])
        verify()
    if count is None:raise RuntimeError('Процесс Whisper завершился без результата.')
    return count

def whisper_worker(args):
    audio,out,options,duration=args
    def emit(*args):print(json.dumps(args,ensure_ascii=True),flush=True)
    try:
        count=transcribe(Path(audio),Path(out),Options(**json.loads(options)),float(duration),threading.Event(),lambda *x:emit('progress',*x),lambda s:emit('log',s))
        emit('done',count)
    except Exception:
        traceback.print_exc();sys.exit(1)

if __name__=='__main__' and len(sys.argv)==6 and sys.argv[1]=='--whisper-worker':
    whisper_worker(sys.argv[2:])

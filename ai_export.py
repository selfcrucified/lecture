"""Compact, local export of lecture materials for subsequent AI analysis."""
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import tempfile
import zipfile
from core import Cancelled, check, lock

# PDF contains the slide images; individual JPEGs would duplicate it.
TEXT_FILES=('slides.csv','lecture.srt','lecture.txt','slide_text.json','regions.json','slide_review.json','term_corrections.json')
PARTIAL_FILES=('lecture.partial.srt','lecture.partial.txt')
BUFFER=1024*1024

def available_materials(folder):
    folder=Path(folder)
    if not folder.is_dir():return []
    def valid(p):
        return p.is_file() and not p.is_symlink() and p.stat().st_size>0
    paths=[]
    pdf=folder/'slides.pdf'
    if valid(pdf):paths.append(pdf)
    elif (folder/'slides').is_dir() and not (folder/'slides').is_symlink():
        paths.extend(sorted(p for p in (folder/'slides').glob('*.jpg') if valid(p)))
    paths.extend(folder/name for name in TEXT_FILES if valid(folder/name))
    if not valid(folder/'lecture.srt') and valid(folder/'lecture.partial.srt'):
        paths.append(folder/'lecture.partial.srt')
    if not valid(folder/'lecture.txt') and valid(folder/'lecture.partial.txt'):
        paths.append(folder/'lecture.partial.txt')
    return paths

def export_zip(records,destination,stop,progress=lambda *_:None):
    """Only outputs explicitly produced by the selected job/queue are exported."""
    destination=Path(destination).resolve()
    destination.parent.mkdir(parents=True,exist_ok=True)
    planned=[];seen=set()
    for record in records:
        check(stop)
        if not record.get('output'):continue
        folder=Path(record['output']).resolve()
        if folder in seen:continue
        seen.add(folder)
        files=available_materials(folder)
        if not files:continue
        planned.append((record,folder,files))
    if not planned:raise ValueError('Нет готовых слайдов или текста для экспорта.')
    # A ZIP may replace another ZIP, never one of the generated materials.
    if destination.suffix.lower()!='.zip':raise ValueError('Выбери файл с расширением .zip.')
    total=sum(p.stat().st_size for _,_,files in planned for p in files)
    written=0
    manifest={'format':'LECTURE-AI','version':1,'created_utc':datetime.now(timezone.utc).isoformat(),'lectures':[]}
    fd,name=tempfile.mkstemp(prefix='lecture-export-',suffix='.tmp',dir=destination.parent)
    os.close(fd);tmp=Path(name)
    try:
        with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            for i,(record,folder,files) in enumerate(planned,1):
                check(stop)
                source=Path(record.get('source') or folder.name).name
                prefix=f'{i:03d}_{folder.name}'
                # The application owns this lock; never read while another process writes.
                with lock(folder/'job.lock'):
                    entry={'source':source,'folder':prefix,'status':record.get('status','Неизвестно'),'test':bool(record.get('test',False)),'files':[]}
                    for p in files:
                        check(stop)
                        arc=prefix+'/'+p.relative_to(folder).as_posix()
                        if not p.is_file():raise FileNotFoundError(p)
                        # Stream large PDFs/JPEGs without retaining their bytes in RAM.
                        with p.open('rb') as src,z.open(arc,'w',force_zip64=True) as dst:
                            while True:
                                check(stop);data=src.read(BUFFER)
                                if not data:break
                                dst.write(data);written+=len(data)
                                progress(min(1,written/max(1,total)),f'Экспорт {i}/{len(planned)}: {p.name}')
                        entry['files'].append(p.relative_to(folder).as_posix())
                    entry['partial']=entry['status']!='Готово' or any('.partial.' in x for x in entry['files'])
                    manifest['lectures'].append(entry)
            z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
            z.writestr('READ_ME.txt','LECTURE: материалы для анализа.\nСопоставляйте слайды и SRT по slides.csv. OCR и Whisper могут ошибаться.\nНе выдумывайте недостающие фрагменты; отмечайте сомнения и таймкоды.\nСтатусы, тестовые и неполные лекции указаны в manifest.json.\n')
        check(stop)
        tmp.replace(destination)
        return destination
    finally:tmp.unlink(missing_ok=True)

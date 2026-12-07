"""Private, optional Tesseract runtime for LECTURE; no system installation."""
from __future__ import annotations
import os
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

DATA=Path(__file__).resolve().parent/'.ocr'/'tessdata'
LANGS=('rus','eng')
BASE='https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/'
PACKAGE='tesserocr==2.13.0'

@contextmanager
def api():
    from tesserocr import PyTessBaseAPI, PSM
    # Tesseract's native Windows path handling may reject non-ASCII absolute
    # paths. The isolated OCR process can safely use an ASCII relative path.
    previous=Path.cwd()
    try:
        os.chdir(DATA)
        with PyTessBaseAPI(path='./',lang='rus+eng',psm=PSM.SPARSE_TEXT) as engine:
            yield engine
    finally:os.chdir(previous)

def check():
    if not all((DATA/(l+'.traineddata')).is_file() for l in LANGS):
        raise RuntimeError('OCR language models missing')
    with api():pass

def download(lang):
    target=DATA/(lang+'.traineddata')
    if target.is_file() and target.stat().st_size>100000:return
    DATA.mkdir(parents=True,exist_ok=True)
    tmp=target.with_name(target.name+'.'+str(os.getpid())+'.tmp')
    try:
        deadline=time.monotonic()+90
        size=0
        with urllib.request.urlopen(BASE+target.name,timeout=15) as src,tmp.open('wb') as dst:
            while True:
                block=src.read(65536)
                if not block:break
                size+=len(block)
                if size>20*1024**2 or time.monotonic()>deadline:raise RuntimeError('OCR download limit')
                dst.write(block)
        if size<100000:raise RuntimeError('Incomplete OCR language download')
        tmp.replace(target)
    finally:tmp.unlink(missing_ok=True)

def setup():
    try:check();print('LECTURE OCR: ready');return
    except Exception:pass
    try:import tesserocr
    except ImportError:
        subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','--disable-pip-version-check','--timeout','15','--retries','1',PACKAGE],check=True,timeout=180)
    for lang in LANGS:download(lang)
    # A real API initialization validates the language files and native DLLs.
    check()
    print('LECTURE OCR: ready')

def recognize_many(paths):
    from PIL import Image
    results=[]
    with api() as engine:
        for path in paths:
            with Image.open(Path(path).resolve(strict=True)) as im:
                engine.SetImage(im.convert('RGB'))
                results.append(engine.GetUTF8Text())
                engine.Clear()
    return results

def recognize(path):
    from PIL import Image
    path=Path(path).resolve(strict=True)
    with api() as engine, Image.open(path) as im:
        engine.SetImage(im.convert('RGB'))
        text=engine.GetUTF8Text()
    sys.stdout.buffer.write(text.encode('utf-8'))

if __name__=='__main__':
    try:
        if sys.argv[1:] == ['--setup']:setup()
        elif sys.argv[1:] == ['--check']:check();print('rus eng')
        elif len(sys.argv)==3 and sys.argv[1]=='--ocr':recognize(sys.argv[2])
        elif len(sys.argv)>=3 and sys.argv[1]=='--ocr-batch':
            import json
            print(json.dumps(recognize_many(sys.argv[2:]),ensure_ascii=False))
        else:raise ValueError('Unknown OCR command')
    except Exception as exc:
        print('LECTURE OCR: '+str(exc),file=sys.stderr)
        sys.exit(1)

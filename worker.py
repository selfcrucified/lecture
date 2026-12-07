"""Console-only worker entry point for frozen LECTURE builds."""
import sys
import json
import traceback

def main():
    mode,*args=sys.argv[1:]
    if mode=='whisper' and len(args)==5 and args[0]=='--whisper-worker':
        from core import whisper_worker
        whisper_worker(args[1:])
    elif mode=='ocr':
        from ocr_runtime import check, recognize, recognize_many
        if args==['--check']:check();print('rus eng',flush=True)
        elif len(args)==2 and args[0]=='--ocr':recognize(args[1])
        elif len(args)>=2 and args[0]=='--ocr-batch':print(json.dumps(recognize_many(args[1:]),ensure_ascii=False),flush=True)
        else:raise ValueError('Unknown OCR operation')
    elif mode=='smoke' and len(args)==2:
        from pathlib import Path
        from core import process, Options
        import threading
        video,dest=map(Path,args)
        out,status,errors=process(video,dest,Options(model='tiny',language='en',auto_glossary=True,title=video.stem),threading.Event(),lambda f,m:print(m,flush=True),lambda s:print(s,flush=True))
        print(out,status,errors,flush=True)
        if status!='Готово':sys.exit(1)
    else:raise ValueError('Unknown worker operation')

if __name__=='__main__':
    try:
        for stream in (sys.stdout,sys.stderr):
            if stream is not None:stream.reconfigure(encoding='utf-8',errors='replace',line_buffering=True)
        main()
    except Exception:
        traceback.print_exc();sys.exit(1)

"""Real offline Russian/English Tesseract integration check."""
from pathlib import Path
import tempfile
import os
import threading
from PIL import Image, ImageDraw, ImageFont
import core
import glossary

with tempfile.TemporaryDirectory(prefix='lecture-ocr-') as tmp:
    root=Path(tmp)
    folder=root/'slides';folder.mkdir()
    font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    font=ImageFont.truetype(str(font_path),54)
    texts=['Salmo salar\nOncorhynchus mykiss','Нитрификация\nАммонификация']
    for i,text in enumerate(texts):
        im=Image.new('RGB',(1400,450),'white')
        ImageDraw.Draw(im).multiline_text((50,65),text,fill='black',font=font,spacing=25)
        im.save(folder/f'{i}.jpg',quality=95)
    (root/'slides.csv').write_text('slide;time;seconds;file\n1;00:00:00;0;0.jpg\n2;00:10:05;605;1.jpg\n',encoding='utf-8')
    stop=threading.Event()
    exe,langs=core.ocr_engine(stop)
    assert exe and 'rus' in langs and 'eng' in langs,(exe,langs)
    if os.environ.get('LECTURE_REQUIRE_PRIVATE_OCR')=='1':assert exe=='@lecture-tesserocr',exe
    opt=core.Options(auto_glossary=True)
    result=core.automatic_glossary(root,opt,stop,lambda *_:None,print)
    print('OCR:',result)
    assert 'salmo salar' in result[0]['text'].lower(),result
    assert 'нитрификация' in result[1]['text'].lower(),result
    plan=core.glossary_plan(root,opt,1200,stop,print)
    assert 'Salmo salar' in plan[0],plan
    assert 'нитрификация' in plan[1],plan
    assert 'нитрификация' not in plan[0],plan
    batch=core.worker_command('ocr','--ocr-batch',folder/'0.jpg',folder/'1.jpg')
    import subprocess,json
    result=subprocess.run(batch,capture_output=True,timeout=90,check=True,**core.win_kwargs())
    texts=json.loads(result.stdout.decode('utf-8'))
    assert len(texts)==2 and 'salmo salar' in texts[0].lower() and 'нитрификация' in texts[1].lower(),texts
    print('OCR, OCR batch and timestamp-aware glossary OK')

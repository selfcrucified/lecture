"""Verify the frozen package rather than source modules."""
import json
import csv
import os
from pathlib import Path
import shutil
import subprocess
import time
import re
from PIL import Image,ImageDraw,ImageFont
import imageio_ffmpeg

def main():
    root=Path('package-test').resolve();root.mkdir(exist_ok=True)
    target=root/'Проверка лекции с пробелами'
    shutil.copytree(Path('dist/LECTURE'),target,dirs_exist_ok=True)
    exe=target/'LECTURE.exe';worker=target/'LECTURE-worker.exe'
    assert exe.is_file() and worker.is_file()
    env=os.environ.copy()
    env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
    env['PATH']=os.pathsep.join([str(Path(os.environ['SystemRoot'])/'System32'),os.environ['SystemRoot']])
    # Prevent hidden dependence on a system Python or Tesseract.
    p=subprocess.Popen([str(exe)],cwd=root,env=env)
    try:
        time.sleep(8)
        assert p.poll() is None,('GUI quit',p.returncode)
    finally:
        if p.poll() is None:p.terminate();p.wait(timeout=15)
    font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'arial.ttf'),54)
    slide=root/'слайд.jpg';image=Image.new('RGB',(1400,788),'white')
    ImageDraw.Draw(image).multiline_text((50,60),'Salmo salar and aquaculture\nНитрификация и химия воды\nOncorhynchus mykiss fish biology',font=font,fill='black',spacing=25)
    image.save(slide,quality=95)
    subprocess.run([str(worker),'ocr','--check'],cwd=root,env=env,check=True,timeout=40)
    recognized=subprocess.check_output([str(worker),'ocr','--ocr',str(slide)],cwd=root,env=env,timeout=40).decode('utf-8')
    print('Packaged OCR:',recognized)
    assert 'salmo salar' in recognized.lower() and 'нитрификация' in recognized.lower(),recognized
    batch=json.loads(subprocess.check_output([str(worker),'ocr','--ocr-batch',str(slide),str(slide)],cwd=root,env=env,timeout=60).decode('utf-8'))
    assert len(batch)==2 and 'salmo salar' in batch[0].lower() and 'нитрификация' in batch[1].lower(),batch
    audio=root/'fixture.wav'
    ps="Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; try { $s.SetOutputToWaveFile($args[0]); $s.Speak('This is a university lecture about fish and biology. Fish live in water and breathe through their gills.') } finally { $s.Dispose() }"
    script=root/'speech.ps1';script.write_text(ps,encoding='utf-8')
    subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),str(audio)],check=True,timeout=60)
    video=root/'рыбы лекция.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y','-loop','1','-framerate','5','-i',str(slide),'-i',str(audio),'-shortest','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',str(video)],check=True,timeout=120)
    dest=root/'результаты'
    subprocess.run([str(worker),'smoke',str(video),str(dest)],cwd=root,env=env,check=True,timeout=900)
    jobs=list(dest.glob('*/job.json'));assert len(jobs)==1,jobs
    out=jobs[0].parent
    for name in ('slides.pdf','slides.csv','regions.json','audio.mp3','lecture.srt','lecture.txt','slide_text.json','glossary_plan.json'):
        assert (out/name).is_file() and (out/name).stat().st_size>0,name
    text=(out/'lecture.srt').read_text(encoding='utf-8')
    assert len(set(re.findall(r'\b(?:fish|water|biology|lecture|gills)\b',text.lower())))>=2,text
    assert 'salmo salar' in (out/'slide_text.json').read_text(encoding='utf-8').lower()
    region_map=json.loads((out/'regions.json').read_text(encoding='utf-8'))
    assert any(item.get('crop') for item in region_map['regions']),region_map
    with (out/'slides.csv').open(encoding='utf-8-sig',newline='') as f:
        slide_rows=list(csv.DictReader(f,delimiter=';'))
    assert slide_rows and float(slide_rows[0]['width'])*float(slide_rows[0]['height'])>=.80,slide_rows
    print('Frozen GUI, OCR, FFmpeg, isolated Whisper and results verified.')

if __name__=='__main__':main()

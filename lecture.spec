# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, copy_metadata
from pathlib import Path

datas=[('design-system/tokens.json','design-system'),('assets/InterVariable.ttf','assets'),('glossary.json','.'),('.ocr/tessdata','.ocr/tessdata'),('lecture-icon.png','.'),('lecture-icon.ico','.')]
binaries=[]
hiddenimports=[]
for package in ('faster_whisper','ctranslate2','tokenizers','huggingface_hub','onnxruntime','tesserocr','tkinterdnd2','imageio_ffmpeg'):
    d,b,h=collect_all(package)
    datas+=d;binaries+=b;hiddenimports+=h
for name in ('faster-whisper','ctranslate2','tokenizers','huggingface-hub','onnxruntime','tesserocr','tkinterdnd2','imageio-ffmpeg'):
    datas+=copy_metadata(name)
# delvewheel-installed native dependencies may live beside package folders.
from PyInstaller.utils.hooks import get_package_paths
for name in ('tesserocr','ctranslate2','av','onnxruntime'):
    base,_=get_package_paths(name)
    dll_dir=Path(base)/(name+'.libs')
    if dll_dir.is_dir():
        binaries += [(str(p),dll_dir.name) for p in dll_dir.glob('*.dll')]
        datas += [(str(p),dll_dir.name) for p in dll_dir.glob('.load-order*')]
common=dict(pathex=[],binaries=binaries,datas=datas,hiddenimports=hiddenimports,
            hookspath=[],runtime_hooks=[],excludes=['torch','tensorflow','matplotlib','pytest'])
gui=Analysis(['app.py'],**common)
worker=Analysis(['worker.py'],**common)
gui_pyz=PYZ(gui.pure)
worker_pyz=PYZ(worker.pure)
app=EXE(gui_pyz,gui.scripts,[],exclude_binaries=True,name='LECTURE',console=False,upx=False,icon='lecture-icon.ico')
child=EXE(worker_pyz,worker.scripts,[],exclude_binaries=True,name='LECTURE-worker',console=True,upx=False)
coll=COLLECT(app,child,gui.binaries,gui.datas,worker.binaries,worker.datas,strip=False,upx=False,name='LECTURE')

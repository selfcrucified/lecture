from __future__ import annotations
import os, queue, subprocess, sys, threading, traceback, time
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import ImageTk
try:from tkinterdnd2 import TkinterDnD, DND_FILES
except ImportError:TkinterDnD=None;DND_FILES=None
from core import Options, process, preview, source_info, quick_test, VERSION, ocr_engine
from glossary import AUTO, DEFAULT, OFF, load_glossary, select_terms, custom_terms, MAX_CUSTOM_CHARS
from batch import run_batch
from ai_export import export_zip, available_materials
from ui_theme import ThemeManager, AnimatedToplevel, animate_window, MOTION

# HX Noire Color Standard 1.0
BG='#050505'; FG='#F5F5F5'; MUTED='#C4C4C4'; PANEL='#111111'
ACCENT='#DC646E'; PRIMARY='#9D404A'; PRIMARY_HOVER='#AC4953'; HOVER='#252525'; RAISED='#202020'; BORDER='#343434'; INFO='#9BBCF5'

class App:
    def __init__(self,root):
        self.root=root; self.theme_manager=ThemeManager(root); globals().update(self.theme_manager.palette); root.title('LECTURE.  /  '+VERSION); root.geometry('820x690'); root.minsize(690,570); root.configure(bg=BG)
        # HX Noire app icon, both source and PyInstaller layouts.
        try:
            icon_dir=Path(__file__).resolve().parent
            if os.name=='nt':root.iconbitmap(default=str(icon_dir/'lecture-icon.ico'))
            else:root.iconphoto(True,tk.PhotoImage(file=str(icon_dir/'lecture-icon.png')))
        except (OSError,tk.TclError):pass
        self.events=queue.Queue(); self.worker=None; self.stop=threading.Event(); self.last_out=None; self.crop=(0.,0.,1.,1.); self.closing=False
        self.video=tk.StringVar(value=sys.argv[1] if len(sys.argv)>1 else ''); self.dest=tk.StringVar(); self.croptext=tk.StringVar(value='Авто: поиск презентации по кадру'); self.model=tk.StringVar(value='small'); self.local=tk.StringVar(); self.language=tk.StringVar(value='Русский'); self.device=tk.StringVar(value='CPU (без видеокарты)'); self.sensitivity=tk.StringVar(value='Обычная'); self.interval=tk.StringVar(value='1'); self.stable=tk.StringVar(value='2'); self.res=tk.StringVar(value='1920'); self.slides=tk.BooleanVar(value=True); self.audio=tk.BooleanVar(value=True); self.srt=tk.BooleanVar(value=True); self.status=tk.StringVar(value='Выбери видеозапись лекции.'); self.percent=tk.StringVar(value='0%')
        self.ocr_status=tk.StringVar(value='OCR: проверка…'); self.fileinfo=tk.StringVar(value='Файл не выбран'); self.elapsed=tk.StringVar(value=''); self.started=None; self.settings_widgets=[]; self.batch_files=[]; self.export_records=[]
        self.glossary_profile=tk.StringVar(value=AUTO); self.custom_glossary=''; self.lecture_context=''
        try:self.glossary_data=load_glossary()
        except (OSError,ValueError):self.glossary_data={};self.glossary_profile.set(OFF)
        style=ttk.Style(); style.theme_use('clam'); style.configure('.',background=BG,foreground=FG,fieldbackground=PANEL,font=(self.theme_manager.font_family,10)); style.configure('TEntry',insertcolor=FG); style.configure('TCombobox',fieldbackground=PANEL,selectbackground=PANEL,selectforeground=FG,arrowcolor=FG); style.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',FG)]); style.configure('TButton',background=PANEL,foreground=FG,padding=(10,7)); style.map('TButton',background=[('active',HOVER),('disabled',RAISED)]); style.configure('Accent.TButton',background=PRIMARY,foreground='white',font=('Segoe UI',11,'bold')); style.map('Accent.TButton',background=[('active',PRIMARY_HOVER),('disabled',BORDER)]); style.configure('TCheckbutton',background=BG,foreground=FG); style.configure('Horizontal.TProgressbar',troughcolor=PANEL,background=ACCENT,bordercolor=PANEL,lightcolor=ACCENT,darkcolor=ACCENT)
        root.option_add('*TCombobox*Listbox.background',PANEL); root.option_add('*TCombobox*Listbox.foreground',FG)
        main=ttk.Frame(root,padding=22); main.pack(fill='both',expand=True); main.columnconfigure(0,weight=1); main.rowconfigure(5,weight=1)
        head=ttk.Frame(main);head.grid(row=0,column=0,sticky='ew',pady=(0,18));head.columnconfigure(0,weight=1)
        brand=tk.Frame(head,bg=BG);brand.grid(row=0,column=0,sticky='w')
        tk.Label(brand,text='LECTURE',font=(self.theme_manager.font_family,27,'bold'),fg=FG,bg=BG,padx=0,pady=0).pack(side='left')
        tk.Label(brand,text='.',font=('Segoe UI',27,'bold'),fg=ACCENT,bg=BG,padx=0,pady=0).pack(side='left')
        ttk.Label(head,text='v'+VERSION,foreground=MUTED).grid(row=0,column=1,sticky='e')
        ttk.Label(head,text='Локальный обработчик видеолекций',foreground=MUTED).grid(row=1,column=0,sticky='w')
        self.theme_button=ttk.Button(head,text=self.theme_manager.label,command=self.toggle_theme);self.theme_button.grid(row=0,column=2,rowspan=2,sticky='e',padx=(10,0))
        ttk.Label(head,textvariable=self.ocr_status,foreground=MUTED).grid(row=1,column=1,sticky='e')
        form=ttk.Frame(main);form.grid(row=1,column=0,sticky='ew');form.columnconfigure(1,weight=1)
        def register(widget):self.settings_widgets.append((widget,str(widget.cget('state'))));return widget
        def label(text,r):ttk.Label(form,text=text).grid(row=r,column=0,sticky='w',pady=5,padx=(0,12))
        def entry(var,r,button,cmd):
            field=register(ttk.Entry(form,textvariable=var));field.grid(row=r,column=1,sticky='ew',pady=4)
            register(ttk.Button(form,text=button,command=cmd)).grid(row=r,column=2,padx=(8,0),sticky='ew')
            return field
        def combo(var,values,r):
            register(ttk.Combobox(form,textvariable=var,values=values,state='readonly')).grid(row=r,column=1,columnspan=2,sticky='ew',pady=4)
        label('Видеозапись',0);self.video_field=entry(self.video,0,'Выбрать…',self.choose_video); self.video_field.configure(state='readonly');self.settings_widgets[-2]=(self.video_field,'readonly')
        ttk.Label(form,textvariable=self.fileinfo,foreground=MUTED).grid(row=1,column=1,sticky='w',pady=(0,6))
        register(ttk.Button(form,text='Очередь…',command=self.queue_dialog)).grid(row=1,column=2,sticky='ew',padx=(8,0),pady=(0,4))
        label('Папка результата',2);entry(self.dest,2,'Выбрать…',self.choose_dest)
        label('Сохранить',3);checks=ttk.Frame(form);checks.grid(row=3,column=1,columnspan=2,sticky='w')
        for var,txt in [(self.slides,'Слайды + PDF'),(self.audio,'MP3'),(self.srt,'SRT + TXT')]:
            register(ttk.Checkbutton(checks,text=txt,variable=var)).pack(side='left',padx=(0,12))
        label('Поиск слайда',4);ttk.Label(form,textvariable=self.croptext,foreground=MUTED).grid(row=4,column=1,sticky='w')
        register(ttk.Button(form,text='Выделить…',command=self.crop_dialog)).grid(row=4,column=2,sticky='ew',padx=(8,0))
        label('Словарь терминов',5)
        register(ttk.Combobox(form,textvariable=self.glossary_profile,values=[AUTO,OFF,*self.glossary_data],state='readonly',width=30)).grid(row=5,column=1,sticky='ew',pady=4)
        register(ttk.Button(form,text='Термины…',command=self.glossary_dialog)).grid(row=5,column=2,sticky='ew',padx=(8,0))
        label('Распознавание',6);self.advanced_summary=tk.StringVar()
        ttk.Label(form,textvariable=self.advanced_summary,foreground=MUTED).grid(row=6,column=1,sticky='w')
        register(ttk.Button(form,text='Настройки…',command=self.advanced_dialog)).grid(row=6,column=2,sticky='ew',padx=(8,0))
        self.update_summary()
        controls=ttk.Frame(main);controls.grid(row=2,column=0,sticky='ew',pady=(20,12));controls.columnconfigure(0,weight=1)
        self.startbtn=ttk.Button(controls,text='ОБРАБОТАТЬ / ПРОДОЛЖИТЬ',style='Accent.TButton',command=self.start);self.startbtn.grid(row=0,column=0,sticky='ew')
        self.cancelbtn=ttk.Button(controls,text='Стоп',command=self.cancel,state='disabled');self.cancelbtn.grid(row=0,column=1,padx=8)
        self.testbtn=ttk.Button(controls,text='Тест 30 сек',command=lambda:self.start(True));self.testbtn.grid(row=0,column=2,padx=(0,8))
        self.openbtn=ttk.Button(controls,text='Результаты',command=self.open_out,state='disabled');self.openbtn.grid(row=0,column=3)
        self.exportbtn=ttk.Button(controls,text='Экспорт для ИИ · ZIP',command=self.export_ai,state='disabled');self.exportbtn.grid(row=1,column=0,columnspan=4,sticky='ew',pady=(8,0))
        line=ttk.Frame(main);line.grid(row=3,column=0,sticky='ew');line.columnconfigure(0,weight=1)
        status_label=ttk.Label(line,textvariable=self.status,foreground=MUTED,wraplength=560);status_label.grid(row=0,column=0,sticky='w')
        line.bind('<Configure>',lambda e:status_label.configure(wraplength=max(150,e.width-65)))
        ttk.Label(line,textvariable=self.percent).grid(row=0,column=1,sticky='e')
        self.bar=ttk.Progressbar(main,maximum=100);self.bar.grid(row=4,column=0,sticky='ew',pady=(6,8))
        logs=ttk.Frame(main);logs.grid(row=5,column=0,sticky='nsew');logs.columnconfigure(0,weight=1);logs.rowconfigure(1,weight=1)
        ttk.Label(logs,text='ЖУРНАЛ',foreground=MUTED,font=(self.theme_manager.font_family,9,'bold')).grid(row=0,column=0,sticky='w',pady=(0,5))
        ttk.Label(logs,textvariable=self.elapsed,foreground=MUTED).grid(row=0,column=1,sticky='e')
        self.log=tk.Text(logs,height=5,bg=PANEL,fg=FG,insertbackground=FG,relief='flat',font=(self.theme_manager.font_family,9),wrap='word',state='disabled',padx=8,pady=8)
        self.log.grid(row=1,column=0,columnspan=2,sticky='nsew');scroll=ttk.Scrollbar(logs,command=self.log.yview);scroll.grid(row=1,column=2,sticky='ns');self.log.configure(yscrollcommand=scroll.set)
        if hasattr(self.video_field,'drop_target_register') and DND_FILES:
            try:
                self.video_field.drop_target_register(DND_FILES);self.video_field.dnd_bind('<<Drop>>',self.drop_video)
                self.fileinfo.set('Перетащи сюда видео или выбери файл')
            except tk.TclError:pass
        if self.video.get():self.set_video(self.video.get())
        root.protocol('WM_DELETE_WINDOW',self.close);root.after(100,self.poll);self.theme_manager.apply();root.after_idle(lambda:animate_window(root,True,MOTION['window']))
        def detect_ocr():
            try:
                exe,langs=ocr_engine(threading.Event())
                msg=('OCR: встроенный · RU / EN' if exe=='@lecture-tesserocr' else 'OCR: '+langs) if exe else 'OCR: недоступен'
            except Exception:msg='OCR: недоступен'
            self.events.put(('ocr',msg))
        threading.Thread(target=detect_ocr,daemon=True).start()
    def toggle_theme(self):
        globals().update(self.theme_manager.toggle())
        self.theme_button.configure(text=self.theme_manager.label)
        self.theme_manager.apply()
    def update_summary(self):
        self.advanced_summary.set(f'{self.model.get()} · {self.language.get()} · '+('GPU' if self.device.get().startswith('NVIDIA') else 'CPU'))
    def advanced_dialog(self):
        if self.worker and self.worker.is_alive():return
        top=AnimatedToplevel(self.root);top.title('Настройки обработки');top.configure(bg=BG);top.transient(self.root);top.grab_set();top.resizable(True,False);top.geometry('660x490');top.minsize(570,450)
        panel=ttk.Frame(top,padding=20);panel.pack(fill='both',expand=True);panel.columnconfigure(1,weight=1)
        ttk.Label(panel,text='Настройки обработки',font=('Segoe UI',16,'bold')).grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,12))
        fields=[
            ('Чувствительность',self.sensitivity,['Низкая (меньше кадров)','Обычная','Высокая (мелкие изменения)']),
            ('Интервал кадров, с',self.interval,['0.5','1','2','3']),
            ('Стабильность слайда, с',self.stable,['1','2','3','4','6']),
            ('Ширина слайдов, px',self.res,['1280','1920','Оригинал']),
            ('Модель Whisper',self.model,['tiny','base','small','medium','large-v3','turbo']),
            ('Язык',self.language,['Русский','Авто','Английский']),
            ('Устройство',self.device,['CPU (без видеокарты)','NVIDIA CUDA (если настроена)'])
        ]
        pending=[]
        for i,(label,var,values) in enumerate(fields,1):
            temporary=tk.StringVar(value=var.get());pending.append((var,temporary))
            ttk.Label(panel,text=label).grid(row=i,column=0,sticky='w',pady=6,padx=(0,10))
            ttk.Combobox(panel,textvariable=temporary,values=values,state='readonly').grid(row=i,column=1,columnspan=2,sticky='ew',pady=4)
        local=tk.StringVar(value=self.local.get())
        ttk.Label(panel,text='Локальная модель').grid(row=8,column=0,sticky='w',pady=6)
        ttk.Entry(panel,textvariable=local).grid(row=8,column=1,sticky='ew')
        ttk.Button(panel,text='Папка…',command=lambda:self.pick_folder(local)).grid(row=8,column=2,padx=(8,0))
        def save():
            for var,temp in pending:var.set(temp.get())
            self.local.set(local.get());self.update_summary();top.destroy()
        ttk.Button(panel,text='Применить',style='Accent.TButton',command=save).grid(row=9,column=1,columnspan=2,sticky='e',pady=(16,0))
    def lock_settings(self,locked):
        for widget,state in self.settings_widgets:widget.configure(state='disabled' if locked else state)
    def update_elapsed(self):
        if self.started is not None:
            seconds=int(time.monotonic()-self.started);h,rest=divmod(seconds,3600);m,s=divmod(rest,60)
            self.elapsed.set(f'Прошло {h:02d}:{m:02d}:{s:02d}')
    def set_video(self,p):
        self.batch_files=[]; self.video.set(str(p)); self.dest.set(str(Path(p).parent/'LECTURE_output')); self.crop=(0.,0.,1.,1.); self.croptext.set('Авто: поиск презентации по кадру')
        try:self.fileinfo.set(f'{Path(p).stat().st_size/1024**2:.1f} МБ')
        except OSError:self.fileinfo.set('Файл недоступен')
    def drop_video(self,event):
        if self.worker and self.worker.is_alive():return 'refuse_drop'
        try:paths=self.root.tk.splitlist(event.data)
        except tk.TclError:return 'refuse_drop'
        valid=[p for p in paths if Path(p).is_file()]
        if valid:
            self.set_batch(valid);return 'copy'
        return 'refuse_drop'
    def choose_video(self):
        paths=self.pick_videos()
        if paths:self.set_batch(paths)
    def pick_videos(self,parent=None):
        return filedialog.askopenfilenames(parent=parent or self.root,filetypes=[('Видео','*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.wmv *.ts *.flv'),('Все файлы','*.*')])
    def set_batch(self,paths):
        files=list(dict.fromkeys(str(Path(p).resolve()) for p in paths))
        if not files:return
        self.set_video(files[0])
        if len(files)>1:
            self.batch_files=files
            self.fileinfo.set(f'Очередь: {len(files)} файлов · первый показан выше')
    def queue_dialog(self):
        if self.worker and self.worker.is_alive():return
        top=tk.Toplevel(self.root);top.title('Очередь лекций');top.configure(bg=BG);top.transient(self.root);top.grab_set();top.geometry('760x430');top.minsize(520,340)
        panel=ttk.Frame(top,padding=16);panel.pack(fill='both',expand=True);panel.columnconfigure(0,weight=1);panel.rowconfigure(2,weight=1)
        ttk.Label(panel,text='Очередь лекций',font=('Segoe UI',16,'bold')).grid(row=0,column=0,columnspan=2,sticky='w')
        ttk.Label(panel,text='Файлы выполняются по порядку. Настройки и папка результата общие.',foreground=MUTED,wraplength=600).grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,12))
        files=list(self.batch_files or ([self.video.get()] if self.video.get() else []))
        items=tk.Listbox(panel,selectmode='extended',bg=PANEL,fg=FG,selectbackground=PRIMARY,selectforeground='white',relief='flat',exportselection=False)
        items.grid(row=2,column=0,sticky='nsew');scroll=ttk.Scrollbar(panel,command=items.yview);scroll.grid(row=2,column=1,sticky='ns');items.configure(yscrollcommand=scroll.set)
        def refresh(indices=()):
            items.delete(0,'end')
            for i,p in enumerate(files,1):items.insert('end',f'{i:02d}  {Path(p).name}  —  {Path(p).parent}')
            for i in indices:items.selection_set(i)
        def add():
            for p in self.pick_videos(top):
                p=str(Path(p).resolve())
                if p not in files:files.append(p)
            refresh()
        def remove():
            for i in reversed(items.curselection()):files.pop(i)
            refresh()
        def move(delta):
            chosen=list(items.curselection())
            if not chosen or min(chosen)+delta<0 or max(chosen)+delta>=len(files):return
            for i in chosen if delta<0 else reversed(chosen):files[i],files[i+delta]=files[i+delta],files[i]
            refresh([i+delta for i in chosen])
        def apply():
            if files:
                # Preserve shared destination and crop for an edited queue.
                dest=self.dest.get();crop=self.crop;croptext=self.croptext.get()
                self.set_batch(files)
                if dest:self.dest.set(dest)
                self.crop=crop;self.croptext.set(croptext)
            else:
                self.batch_files=[];self.video.set('');self.fileinfo.set('Файл не выбран')
            top.destroy()
        buttons=ttk.Frame(panel);buttons.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(12,0))
        for label,cmd in [('Добавить…',add),('Удалить',remove),('↑',lambda:move(-1)),('↓',lambda:move(1))]:
            ttk.Button(buttons,text=label,command=cmd).pack(side='left',padx=(0,5))
        ttk.Button(buttons,text='Применить',style='Accent.TButton',command=apply).pack(side='right')
        refresh()
    def pick_folder(self,var):
        p=filedialog.askdirectory();
        if p: var.set(p)
    def choose_dest(self): self.pick_folder(self.dest)
    def crop_dialog(self):
        p=self.video.get().strip()
        if not Path(p).is_file(): messagebox.showerror('Видео','Сначала выбери видео.'); return
        if self.worker and self.worker.is_alive():return
        top=tk.Toplevel(self.root); top.title('Область презентации'); top.configure(bg=BG); top.transient(self.root); top.grab_set(); top.geometry('850x660'); top.minsize(540,420)
        bar=ttk.Frame(top,padding=8); bar.pack(fill='x'); ttk.Label(bar,text='Кадр на секунде:').pack(side='left'); sec=tk.StringVar(value='0'); ttk.Entry(bar,textvariable=sec,width=9).pack(side='left',padx=6)
        cv=tk.Canvas(top,bg=PANEL,highlightthickness=0); cv.pack(fill='both',expand=True,padx=8,pady=4)
        foot=ttk.Frame(top,padding=8); foot.pack(fill='x'); ttk.Label(foot,text='По умолчанию поиск по всему кадру. Для сложных записей можно обвести слайд вручную.').pack(side='left')
        current={'image':None,'photo':None,'bounds':None,'start':None,'rect':None,'crop':self.crop}
        def draw(_=None):
            im=current['image'];
            if im is None:return
            w,h=im.size; scale=min(max(1,cv.winfo_width()-4)/w,max(1,cv.winfo_height()-4)/h); nw,nh=max(1,int(w*scale)),max(1,int(h*scale)); x=(cv.winfo_width()-nw)/2; y=(cv.winfo_height()-nh)/2
            current['photo']=ImageTk.PhotoImage(im.resize((nw,nh))); cv.delete('all'); cv.create_image(x,y,anchor='nw',image=current['photo']); current['bounds']=(x,y,nw,nh)
            a,b,c,d=current['crop']; current['rect']=cv.create_rectangle(x+a*nw,y+b*nh,x+c*nw,y+d*nh,outline=INFO,width=3)
        def load():
            try: current['image']=preview(p,float(sec.get().replace(',','.'))); draw()
            except Exception as e: messagebox.showerror('Кадр',str(e),parent=top)
        def point(e):
            x,y,w,h=current['bounds']; return max(0,min(1,(e.x-x)/w)),max(0,min(1,(e.y-y)/h))
        def down(e):
            if current['bounds']:current['start']=point(e)
        def move(e):
            if current['start'] is None:return
            a,b=current['start']; c,d=point(e); current['crop']=(min(a,c),min(b,d),max(a,c),max(b,d)); draw()
        def up(e): move(e); current['start']=None
        def reset(): current['crop']=(0.,0.,1.,1.); draw()
        def save():
            a,b,c,d=current['crop'];
            if c-a<.05 or d-b<.05: messagebox.showerror('Область','Выдели область побольше.',parent=top);return
            self.crop=current['crop']; self.croptext.set('Авто: поиск презентации по кадру' if self.crop==(0.,0.,1.,1.) else f'Область: {(c-a)*100:.0f}% × {(d-b)*100:.0f}% кадра'); top.destroy()
        ttk.Button(bar,text='Показать кадр',command=load).pack(side='left'); ttk.Button(foot,text='Применить',style='Accent.TButton',command=save).pack(side='right'); ttk.Button(foot,text='Автоматически',command=reset).pack(side='right',padx=6)
        cv.bind('<Configure>',draw); cv.bind('<ButtonPress-1>',down); cv.bind('<B1-Motion>',move); cv.bind('<ButtonRelease-1>',up); top.after(100,load)
    def glossary_dialog(self):
        if self.worker and self.worker.is_alive():return
        top=tk.Toplevel(self.root); top.title('Научная терминология'); top.configure(bg=BG); top.transient(self.root); top.grab_set(); top.geometry('700x650'); top.minsize(480,490)
        panel=ttk.Frame(top,padding=14); panel.pack(fill='both',expand=True)
        profile=self.glossary_profile.get()
        ttk.Label(panel,text=profile,font=('Segoe UI',12,'bold'),wraplength=620).pack(anchor='w')
        terms=self.glossary_data.get(profile,[])
        if profile==AUTO:
            terms=list(dict.fromkeys(x for group in self.glossary_data.values() for x in group))
            note=f'Автоподбор из {len(terms)} записей по тексту слайдов. OCR устанавливается через START.bat; без него используется название файла.'
        else:note=f'Встроенных терминов: {len(terms)}. В Whisper передаётся ограниченная подборка.'
        ttk.Label(panel,text=note,wraplength=620).pack(anchor='w',pady=(4,6))
        preview=tk.Text(panel,height=8,bg=PANEL,fg=FG,wrap='word',relief='flat')
        preview.pack(fill='both',expand=True);preview.insert('1.0',', '.join(terms));preview.configure(state='disabled')
        ttk.Label(panel,text='Дополнительные термины (через запятую или с новой строки)').pack(anchor='w',pady=(10,4))
        edit=tk.Text(panel,height=6,bg=PANEL,fg=FG,insertbackground=FG,wrap='word',relief='flat')
        edit.pack(fill='both',expand=True);edit.insert('1.0',self.custom_glossary)
        ttk.Label(panel,text='Контекст лекции (необязательно; например, тема или название курса)').pack(anchor='w',pady=(10,4))
        context=tk.StringVar(value=self.lecture_context);ttk.Entry(panel,textvariable=context).pack(fill='x')
        def load():
            p=filedialog.askopenfilename(parent=top,filetypes=[('Текст','*.txt'),('Все файлы','*.*')])
            if not p:return
            try:
                with open(p,'r',encoding='utf-8-sig') as src:value=src.read(MAX_CUSTOM_CHARS+1)
                custom_terms(value);edit.delete('1.0','end');edit.insert('1.0',value)
            except (OSError,ValueError) as exc:messagebox.showerror('Словарь',str(exc),parent=top)
        def save():
            value=edit.get('1.0','end-1c');ctx=context.get().strip()
            try:
                custom_terms(value)
                if len(ctx)>300:raise ValueError('Контекст: максимум 300 символов.')
            except ValueError as exc:messagebox.showerror('Словарь',str(exc),parent=top);return
            self.custom_glossary=value;self.lecture_context=ctx;top.destroy()
        buttons=ttk.Frame(panel);buttons.pack(fill='x',pady=(10,0))
        ttk.Button(buttons,text='Импорт TXT',command=load).pack(side='left')
        ttk.Button(buttons,text='Применить',style='Accent.TButton',command=save).pack(side='right')
    def start(self,test=False):
        if self.worker and self.worker.is_alive():return
        p=Path(self.video.get().strip()); dest=self.dest.get().strip(); local=self.local.get().strip()
        files=[p] if test or not self.batch_files else [Path(x) for x in self.batch_files]
        if not self.video.get().strip() or (len(files)==1 and not p.is_file()):messagebox.showerror('Видео','Выбери существующий видеофайл.');return
        if not dest:dest=str(p.parent/'LECTURE_output'); self.dest.set(dest)
        if not any([self.slides.get(),self.audio.get(),self.srt.get()]):messagebox.showerror('Результаты','Выбери хотя бы один тип результата.');return
        if self.srt.get() and local and not Path(local).is_dir():messagebox.showerror('Модель','Папка локальной модели не найдена.');return
        try:terms=select_terms(self.glossary_profile.get(),self.custom_glossary,p.stem) if self.srt.get() else ()
        except (OSError,ValueError) as exc:messagebox.showerror('Словарь',str(exc));return
        opt=Options(interval=float(self.interval.get()),stable=float(self.stable.get()),sensitivity={'Низкая (меньше кадров)':.035,'Обычная':.008,'Высокая (мелкие изменения)':.003}[self.sensitivity.get()],crop=self.crop,slides=self.slides.get(),audio=self.audio.get(),transcript=self.srt.get(),model=local or self.model.get(),language={'Русский':'ru','Авто':None,'Английский':'en'}[self.language.get()],device='cuda' if self.device.get().startswith('NVIDIA') else 'cpu',max_width=0 if self.res.get()=='Оригинал' else int(self.res.get()),terms=terms,context=self.lecture_context if self.srt.get() else '',auto_glossary=self.srt.get() and self.glossary_profile.get()==AUTO,title=p.stem if self.srt.get() and self.glossary_profile.get()==AUTO else '',auto_detect=self.crop==(0.,0.,1.,1.))
        try:
            jobs=[(path,replace(opt,terms=select_terms(self.glossary_profile.get(),self.custom_glossary,path.stem) if opt.transcript else (),title=path.stem if opt.auto_glossary else '')) for path in files]
        except (OSError,ValueError) as exc:messagebox.showerror('Словарь',str(exc));return
        if len(jobs)>1 and self.crop!=(0.,0.,1.,1.) and not messagebox.askyesno('Очередь','Выбранная область слайда применяется ко всем видео. Продолжить?'):return
        self.lock_settings(True);self.started=time.monotonic();self.update_elapsed()
        self.stop.clear(); self.last_out=None; self.export_records=[];self.exportbtn.configure(state='disabled'); self.startbtn.configure(state='disabled'); self.testbtn.configure(state='disabled'); self.cancelbtn.configure(state='normal'); self.openbtn.configure(state='disabled'); self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled');self.bar.stop();self.bar.configure(mode='determinate',value=0); self.percent.set('0%');self.status.set('Подготовка…')
        def job():
            try:
                progress=lambda f,m:self.events.put(('progress',f,m));log=lambda s:self.events.put(('log',s))
                if len(jobs)>1:res=run_batch(jobs,dest,self.stop,progress,log,on_result=lambda rec:self.events.put(('record',rec)))
                else:
                    res=(quick_test if test else process)(jobs[0][0],dest,jobs[0][1],self.stop,progress,log)
                    self.events.put(('record',{'source':str(jobs[0][0]),'output':str(res[0]),'status':res[1],'test':test}))
                self.events.put(('done',*res))
            except Exception: self.events.put(('error',traceback.format_exc()))
        self.worker=threading.Thread(target=job,daemon=True);self.worker.start()
    def append(self,s):
        self.log.configure(state='normal');self.log.insert('end',s+'\n');
        if int(self.log.index('end-1c').split('.')[0])>1500:self.log.delete('1.0','201.0')
        self.log.see('end');self.log.configure(state='disabled')
    def poll(self):
        try:
            while True:
                event=self.events.get_nowait(); kind=event[0]
                if kind=='ocr':self.ocr_status.set(event[1])
                elif kind=='record':self.export_records.append(event[1])
                elif kind=='log':self.append(event[1])
                elif kind=='progress':
                    _,f,msg=event;self.status.set(msg)
                    if f is None:
                        if str(self.bar['mode'])!='indeterminate':self.bar.configure(mode='indeterminate');self.bar.start(12)
                        self.percent.set('…')
                    else:
                        self.bar.stop();self.bar.configure(mode='determinate',value=max(0,min(100,f*100)));self.percent.set(f'{max(0,min(100,f*100)):.0f}%')
                elif kind in ('export_done','export_error'):
                    self.update_elapsed();self.started=None;self.lock_settings(False);self.bar.stop()
                    self.startbtn.configure(state='normal');self.testbtn.configure(state='normal');self.cancelbtn.configure(state='disabled');self.exportbtn.configure(state='normal')
                    if kind=='export_done':
                        self.bar.configure(mode='determinate',value=100);self.percent.set('100%');self.status.set('ZIP готов');self.append('Архив: '+str(event[1]))
                    else:
                        self.bar.configure(mode='determinate',value=0);self.percent.set('0%');self.status.set('Экспорт остановлен' if self.stop.is_set() else 'Ошибка экспорта');self.append(event[1])
                    if self.closing:self.root.destroy();return
                elif kind in ('done','error'):
                    self.update_elapsed();self.started=None;self.lock_settings(False)
                    self.bar.stop();self.startbtn.configure(state='normal');self.testbtn.configure(state='normal');self.cancelbtn.configure(state='disabled')
                    if kind=='done':
                        _,out,status,errors=event; self.last_out=out;self.openbtn.configure(state='normal');self.status.set(status)
                        if errors:self.append('\nОшибки:\n'+'\n'.join(errors))
                    else:self.status.set('Ошибка');self.append(event[1])
                    if any(r.get('output') and available_materials(r['output']) for r in self.export_records):self.exportbtn.configure(state='normal')
                    if self.closing:self.root.destroy();return
        except queue.Empty:pass
        self.update_elapsed()
        self.root.after(100,self.poll)
    def cancel(self):self.stop.set();self.cancelbtn.configure(state='disabled');self.status.set('Остановка после текущей операции…')
    def export_ai(self):
        if self.worker and self.worker.is_alive():return
        records=[dict(r) for r in self.export_records if r.get('output') and available_materials(r['output'])]
        if not records:return
        if any(r.get('status')!='Готово' or r.get('test') for r in records):
            if not messagebox.askyesno('Экспорт','В архив войдут неполные или тестовые материалы. Продолжить?'):return
        name=(Path(records[0]['source']).stem+'_AI.zip') if len(records)==1 else 'LECTURE_AI.zip'
        path=filedialog.asksaveasfilename(parent=self.root,title='Экспорт материалов для ИИ',defaultextension='.zip',filetypes=[('ZIP-архив','*.zip')],initialfile=name,initialdir=str(self.last_out or Path.home()))
        if not path:return
        self.lock_settings(True);self.stop.clear();self.started=time.monotonic()
        self.startbtn.configure(state='disabled');self.testbtn.configure(state='disabled');self.exportbtn.configure(state='disabled');self.cancelbtn.configure(state='normal')
        self.status.set('Создание ZIP…');self.bar.configure(mode='determinate',value=0);self.percent.set('0%')
        def job():
            try:
                out=export_zip(records,path,self.stop,lambda f,m:self.events.put(('progress',f,m)))
                self.events.put(('export_done',out))
            except Exception as exc:self.events.put(('export_error',str(exc) or 'Экспорт отменён'))
        self.worker=threading.Thread(target=job,daemon=True);self.worker.start()
    def open_out(self):
        if self.last_out:
            if os.name=='nt':os.startfile(self.last_out)
            else:subprocess.Popen(['xdg-open',str(self.last_out)])
    def close(self):
        if self.worker and self.worker.is_alive():
            if messagebox.askyesno('Выход','Остановить обработку и закрыть программу после завершения текущей операции?'):self.closing=True;self.cancel()
        else:self.root.destroy()

def create_root():
    if TkinterDnD is not None:
        try:return TkinterDnD.Tk()
        except (tk.TclError,RuntimeError):pass
    return tk.Tk()

if __name__=='__main__':
    root=create_root();App(root);root.mainloop()

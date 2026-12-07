from __future__ import annotations
import os, queue, subprocess, sys, threading, traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import ImageTk
from core import Options, process, preview, source_info, quick_test, VERSION
from glossary import AUTO, DEFAULT, OFF, load_glossary, select_terms, custom_terms, MAX_CUSTOM_CHARS

BG='#16191f'; FG='#e8edf4'; MUTED='#a0acba'; PANEL='#222731'; BLUE='#4f82e8'

class App:
    def __init__(self,root):
        self.root=root; root.title('LECTURE.  /  '+VERSION); root.geometry('850x800'); root.minsize(720,690); root.configure(bg=BG)
        self.events=queue.Queue(); self.worker=None; self.stop=threading.Event(); self.last_out=None; self.crop=(0.,0.,1.,1.); self.closing=False
        self.video=tk.StringVar(value=sys.argv[1] if len(sys.argv)>1 else ''); self.dest=tk.StringVar(); self.croptext=tk.StringVar(value='Весь кадр'); self.model=tk.StringVar(value='small'); self.local=tk.StringVar(); self.language=tk.StringVar(value='Русский'); self.device=tk.StringVar(value='CPU (без видеокарты)'); self.sensitivity=tk.StringVar(value='Обычная'); self.interval=tk.StringVar(value='1'); self.stable=tk.StringVar(value='2'); self.res=tk.StringVar(value='1920'); self.slides=tk.BooleanVar(value=True); self.audio=tk.BooleanVar(value=True); self.srt=tk.BooleanVar(value=True); self.status=tk.StringVar(value='Выбери видеозапись лекции.'); self.percent=tk.StringVar(value='0%')
        self.glossary_profile=tk.StringVar(value=AUTO); self.custom_glossary=''; self.lecture_context=''
        try:self.glossary_data=load_glossary()
        except (OSError,ValueError):self.glossary_data={};self.glossary_profile.set(OFF)
        style=ttk.Style(); style.theme_use('clam'); style.configure('.',background=BG,foreground=FG,fieldbackground=PANEL,font=('Segoe UI',10)); style.configure('TEntry',insertcolor=FG); style.configure('TCombobox',fieldbackground=PANEL,selectbackground=PANEL,selectforeground=FG,arrowcolor=FG); style.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',FG)]); style.configure('TButton',background=PANEL,foreground=FG,padding=(10,7)); style.map('TButton',background=[('active','#343d4b'),('disabled','#20252c')]); style.configure('Accent.TButton',background=BLUE,foreground='white',font=('Segoe UI',11,'bold')); style.map('Accent.TButton',background=[('active','#6496fa'),('disabled','#343d4b')]); style.configure('TCheckbutton',background=BG,foreground=FG); style.configure('Horizontal.TProgressbar',troughcolor=PANEL,background=BLUE,bordercolor=PANEL,lightcolor=BLUE,darkcolor=BLUE)
        root.option_add('*TCombobox*Listbox.background',PANEL); root.option_add('*TCombobox*Listbox.foreground',FG)
        main=ttk.Frame(root,padding=20); main.pack(fill='both',expand=True); main.columnconfigure(1,weight=1); main.rowconfigure(17,weight=1)
        def label(text,r): ttk.Label(main,text=text).grid(row=r,column=0,sticky='w',pady=5,padx=(0,12))
        def entry(var,r,button,cmd): ttk.Entry(main,textvariable=var).grid(row=r,column=1,sticky='ew',pady=4); ttk.Button(main,text=button,command=cmd).grid(row=r,column=2,padx=(8,0),sticky='ew')
        def combo(var,values,r): ttk.Combobox(main,textvariable=var,values=values,state='readonly').grid(row=r,column=1,columnspan=2,sticky='ew',pady=3)
        ttk.Label(main,text='LECTURE.',font=('Segoe UI',27,'bold')).grid(row=0,column=0,columnspan=3,sticky='w'); ttk.Label(main,text='Видеолекция → слайды · аудио · текст',foreground=MUTED).grid(row=1,column=0,columnspan=3,sticky='w',pady=(0,12))
        label('Видеозапись',2); entry(self.video,2,'Выбрать…',self.choose_video)
        label('Папка результата',3); entry(self.dest,3,'Выбрать…',self.choose_dest)
        label('Сохранить',4); checks=ttk.Frame(main); checks.grid(row=4,column=1,columnspan=2,sticky='w');
        for var,txt in [(self.slides,'Слайды + PDF'),(self.audio,'MP3'),(self.srt,'SRT + TXT')]: ttk.Checkbutton(checks,text=txt,variable=var).pack(side='left',padx=(0,12))
        label('Область слайда',5); ttk.Label(main,textvariable=self.croptext,foreground=MUTED).grid(row=5,column=1,sticky='w'); ttk.Button(main,text='Выделить…',command=self.crop_dialog).grid(row=5,column=2,sticky='ew',padx=(8,0))
        label('Чувствительность',6); combo(self.sensitivity,['Низкая (меньше кадров)','Обычная','Высокая (мелкие изменения)'],6)
        label('Интервал / стабильность, с',7); f=ttk.Frame(main); f.grid(row=7,column=1,columnspan=2,sticky='ew'); f.columnconfigure(0,weight=1); f.columnconfigure(1,weight=1); ttk.Combobox(f,textvariable=self.interval,values=['0.5','1','2','3'],state='readonly',width=8).grid(row=0,column=0,sticky='ew',padx=(0,4)); ttk.Combobox(f,textvariable=self.stable,values=['1','2','3','4','6'],state='readonly',width=8).grid(row=0,column=1,sticky='ew')
        label('Ширина слайдов, px',8); combo(self.res,['1280','1920','Оригинал'],8)
        label('Модель Whisper',9); combo(self.model,['tiny','base','small','medium','large-v3','turbo'],9)
        label('Локальная модель (необяз.)',10); entry(self.local,10,'Папка…',lambda:self.pick_folder(self.local))
        label('Язык',11); combo(self.language,['Русский','Авто','Английский'],11)
        label('Устройство',12); combo(self.device,['CPU (без видеокарты)','NVIDIA CUDA (если настроена)'],12)
        label('Словарь терминов',13); ttk.Combobox(main,textvariable=self.glossary_profile,values=[AUTO,OFF,*self.glossary_data],state='readonly',width=34).grid(row=13,column=1,sticky='ew',pady=4); ttk.Button(main,text='Термины…',command=self.glossary_dialog).grid(row=13,column=2,sticky='ew',padx=(8,0))
        controls=ttk.Frame(main); controls.grid(row=14,column=0,columnspan=3,sticky='ew',pady=(13,6)); controls.columnconfigure(0,weight=1); self.startbtn=ttk.Button(controls,text='ОБРАБОТАТЬ / ПРОДОЛЖИТЬ',style='Accent.TButton',command=self.start); self.startbtn.grid(row=0,column=0,sticky='ew'); self.cancelbtn=ttk.Button(controls,text='Стоп',command=self.cancel,state='disabled'); self.cancelbtn.grid(row=0,column=1,padx=8); self.openbtn=ttk.Button(controls,text='Результаты',command=self.open_out,state='disabled'); self.openbtn.grid(row=0,column=3); self.testbtn=ttk.Button(controls,text='Тест 30 сек',command=lambda:self.start(True)); self.testbtn.grid(row=0,column=2,padx=(0,8))
        line=ttk.Frame(main); line.grid(row=15,column=0,columnspan=3,sticky='ew'); line.columnconfigure(0,weight=1); ttk.Label(line,textvariable=self.status,foreground=MUTED).grid(row=0,column=0,sticky='w'); ttk.Label(line,textvariable=self.percent).grid(row=0,column=1,sticky='e'); self.bar=ttk.Progressbar(main,maximum=100); self.bar.grid(row=16,column=0,columnspan=3,sticky='ew',pady=(5,9))
        self.log=tk.Text(main,height=6,bg=PANEL,fg=FG,insertbackground=FG,relief='flat',font=('Consolas',9),wrap='word',state='disabled'); self.log.grid(row=17,column=0,columnspan=3,sticky='nsew'); scroll=ttk.Scrollbar(main,command=self.log.yview); scroll.grid(row=17,column=3,sticky='ns'); self.log.configure(yscrollcommand=scroll.set)
        if self.video.get(): self.set_video(self.video.get())
        root.protocol('WM_DELETE_WINDOW',self.close); root.after(100,self.poll)
    def set_video(self,p):
        self.video.set(p); self.dest.set(str(Path(p).parent/'LECTURE_output')); self.crop=(0.,0.,1.,1.); self.croptext.set('Весь кадр')
    def choose_video(self):
        p=filedialog.askopenfilename(filetypes=[('Видео','*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.wmv *.ts *.flv'),('Все файлы','*.*')]);
        if p:self.set_video(p)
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
        cv=tk.Canvas(top,bg='#101216',highlightthickness=0); cv.pack(fill='both',expand=True,padx=8,pady=4)
        foot=ttk.Frame(top,padding=8); foot.pack(fill='x'); ttk.Label(foot,text='Мышью обведи сам слайд, исключая лишние окна.').pack(side='left')
        current={'image':None,'photo':None,'bounds':None,'start':None,'rect':None,'crop':self.crop}
        def draw(_=None):
            im=current['image'];
            if im is None:return
            w,h=im.size; scale=min(max(1,cv.winfo_width()-4)/w,max(1,cv.winfo_height()-4)/h); nw,nh=max(1,int(w*scale)),max(1,int(h*scale)); x=(cv.winfo_width()-nw)/2; y=(cv.winfo_height()-nh)/2
            current['photo']=ImageTk.PhotoImage(im.resize((nw,nh))); cv.delete('all'); cv.create_image(x,y,anchor='nw',image=current['photo']); current['bounds']=(x,y,nw,nh)
            a,b,c,d=current['crop']; current['rect']=cv.create_rectangle(x+a*nw,y+b*nh,x+c*nw,y+d*nh,outline='#58a6ff',width=3)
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
            self.crop=current['crop']; self.croptext.set('Весь кадр' if self.crop==(0.,0.,1.,1.) else f'Область: {(c-a)*100:.0f}% × {(d-b)*100:.0f}% кадра'); top.destroy()
        ttk.Button(bar,text='Показать кадр',command=load).pack(side='left'); ttk.Button(foot,text='Применить',style='Accent.TButton',command=save).pack(side='right'); ttk.Button(foot,text='Весь кадр',command=reset).pack(side='right',padx=6)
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
        if not p.is_file():messagebox.showerror('Видео','Выбери существующий видеофайл.');return
        if not dest:dest=str(p.parent/'LECTURE_output'); self.dest.set(dest)
        if not any([self.slides.get(),self.audio.get(),self.srt.get()]):messagebox.showerror('Результаты','Выбери хотя бы один тип результата.');return
        if self.srt.get() and local and not Path(local).is_dir():messagebox.showerror('Модель','Папка локальной модели не найдена.');return
        try:terms=select_terms(self.glossary_profile.get(),self.custom_glossary,p.stem) if self.srt.get() else ()
        except (OSError,ValueError) as exc:messagebox.showerror('Словарь',str(exc));return
        opt=Options(interval=float(self.interval.get()),stable=float(self.stable.get()),sensitivity={'Низкая (меньше кадров)':.065,'Обычная':.025,'Высокая (мелкие изменения)':.009}[self.sensitivity.get()],crop=self.crop,slides=self.slides.get(),audio=self.audio.get(),transcript=self.srt.get(),model=local or self.model.get(),language={'Русский':'ru','Авто':None,'Английский':'en'}[self.language.get()],device='cuda' if self.device.get().startswith('NVIDIA') else 'cpu',max_width=0 if self.res.get()=='Оригинал' else int(self.res.get()),terms=terms,context=self.lecture_context if self.srt.get() else '',auto_glossary=self.srt.get() and self.glossary_profile.get()==AUTO,title=p.stem if self.srt.get() and self.glossary_profile.get()==AUTO else '')
        self.stop.clear(); self.last_out=None; self.startbtn.configure(state='disabled'); self.testbtn.configure(state='disabled'); self.cancelbtn.configure(state='normal'); self.openbtn.configure(state='disabled'); self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled');self.bar.stop();self.bar.configure(mode='determinate',value=0); self.percent.set('0%');self.status.set('Подготовка…')
        def job():
            try: res=(quick_test if test else process)(p,dest,opt,self.stop,lambda f,m:self.events.put(('progress',f,m)),lambda s:self.events.put(('log',s))); self.events.put(('done',*res))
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
                if kind=='log':self.append(event[1])
                elif kind=='progress':
                    _,f,msg=event;self.status.set(msg)
                    if f is None:
                        if str(self.bar['mode'])!='indeterminate':self.bar.configure(mode='indeterminate');self.bar.start(12)
                        self.percent.set('…')
                    else:
                        self.bar.stop();self.bar.configure(mode='determinate',value=max(0,min(100,f*100)));self.percent.set(f'{max(0,min(100,f*100)):.0f}%')
                elif kind in ('done','error'):
                    self.bar.stop();self.startbtn.configure(state='normal');self.testbtn.configure(state='normal');self.cancelbtn.configure(state='disabled')
                    if kind=='done':
                        _,out,status,errors=event; self.last_out=out;self.openbtn.configure(state='normal');self.status.set(status)
                        if errors:self.append('\nОшибки:\n'+'\n'.join(errors))
                    else:self.status.set('Ошибка');self.append(event[1])
                    if self.closing:self.root.destroy();return
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def cancel(self):self.stop.set();self.cancelbtn.configure(state='disabled');self.status.set('Остановка после текущей операции…')
    def open_out(self):
        if self.last_out:
            if os.name=='nt':os.startfile(self.last_out)
            else:subprocess.Popen(['xdg-open',str(self.last_out)])
    def close(self):
        if self.worker and self.worker.is_alive():
            if messagebox.askyesno('Выход','Остановить обработку и закрыть программу после завершения текущей операции?'):self.closing=True;self.cancel()
        else:self.root.destroy()

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()

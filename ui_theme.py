"""HX Noire theme tokens, persistence and restrained Tk window motion."""
from __future__ import annotations
import ctypes
import json
import os
import re
from pathlib import Path
import tkinter as tk
from tkinter import ttk

def _load_palettes():
    fallback = {
      "dark":{"BG":"#050505","PANEL":"#111111","HEADER":"#161616","RAISED":"#202020","HOVER":"#252525","BORDER":"#343434","FG":"#F5F5F5","MUTED":"#C4C4C4","DIM":"#777777","ACCENT":"#DC646E","PRIMARY":"#9D404A","PRIMARY_HOVER":"#AC4953","SUCCESS":"#80D5A2","DANGER":"#FF929B","WARNING":"#D6B66C","INFO":"#9BBCF5","ORANGE":"#E0A075","PURPLE":"#B79CE5","ON_PRIMARY":"#FFFFFF"},
      "light":{"BG":"#F2F2F2","PANEL":"#FFFFFF","HEADER":"#FFFFFF","RAISED":"#E4E4E4","HOVER":"#DCDCDC","BORDER":"#D0D0D0","FG":"#171717","MUTED":"#606060","DIM":"#929292","ACCENT":"#DC646E","PRIMARY":"#9D404A","PRIMARY_HOVER":"#AC4953","SUCCESS":"#347653","DANGER":"#9D404A","WARNING":"#80601F","INFO":"#315F98","ORANGE":"#92542E","PURPLE":"#674497","ON_PRIMARY":"#FFFFFF"}
    }
    try:
        spec=json.loads((Path(__file__).resolve().parent/"design-system"/"tokens.json").read_text(encoding="utf-8"))
        sig=spec["signature"];out={}
        for name,theme in spec["themes"].items():
            out[name]={"BG":theme["background"],"PANEL":theme["surface"],"HEADER":theme["header"],"RAISED":theme["raised"],"HOVER":theme["hover"],"BORDER":theme["border"],"FG":theme["text"],"MUTED":theme["muted"],"DIM":theme["disabled"],"ACCENT":sig["red"],"PRIMARY":theme["primary"],"PRIMARY_HOVER":sig["deep_red_hover"],"SUCCESS":theme["success"],"DANGER":theme["danger"],"WARNING":theme["warning"],"INFO":theme["info"],"ORANGE":theme["orange"],"PURPLE":theme["purple"],"ON_PRIMARY":theme["on_primary"]}
        return out
    except (OSError,ValueError,KeyError,TypeError):
        return fallback

PALETTES = _load_palettes()

def _load_motion():
    try:
        spec=json.loads((Path(__file__).resolve().parent/"design-system"/"tokens.json").read_text(encoding="utf-8"))
        return spec["motion"]["durations_ms"]
    except (OSError,ValueError,KeyError,TypeError):
        return {"instant":0,"micro":120,"press":150,"control":180,"menu":180,"screen":220,"icon":260,"panel":260,"dialog":280,"window":320,"startup":1800}

MOTION = _load_motion()

def _settings_path() -> Path:
    base = Path(os.environ.get("APPDATA") or (Path.home()/".config"))
    return base / "HX Bureau" / "LECTURE" / "settings.json"

def motion_enabled():
    if os.name != "nt": return True
    try:
        value=ctypes.c_int()
        return bool(ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(value),0) and value.value)
    except (AttributeError,OSError): return True

def animate_window(window, opening=True, duration=None):
    if duration is None: duration=MOTION['window']
    """Fade app-owned windows with a tiny vertical movement where supported."""
    if not motion_enabled():
        if not opening:
            try: tk.Toplevel.destroy(window)
            except tk.TclError: pass
        return
    try:
        if not window.winfo_exists(): return
        window.attributes("-alpha", 0.0 if opening else 1.0)
    except (tk.TclError, RuntimeError): return
    steps = max(1, round(duration / 16))
    def tick(i=0):
        try:
            if not window.winfo_exists(): return
            t = min(1.0, i / steps)
            eased = 1 - (1-t) ** 3 if opening else t ** 2
            alpha = eased if opening else 1-eased
            window.attributes("-alpha", max(0.0, min(1.0, alpha)))
            if i < steps: window.after(16, lambda: tick(i+1))
            elif not opening: tk.Toplevel.destroy(window)
        except (tk.TclError, RuntimeError): pass
    try: window.after_idle(lambda: tick(0))
    except tk.TclError: pass

class AnimatedToplevel(tk.Toplevel):
    """Toplevel with a consistent entrance and reverse close transition."""
    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self._hx_destroying = False
        manager = getattr(master, "_hx_theme_manager", None)
        if manager:
            manager.apply_to(self)
            self.after_idle(lambda: manager.apply_to(self))
        animate_window(self, True, MOTION['dialog'])
    def destroy(self):
        if self._hx_destroying: return
        self._hx_destroying = True
        try: self.grab_release()
        except tk.TclError: pass
        if not motion_enabled():
            try: tk.Toplevel.destroy(self)
            except tk.TclError: pass
            return
        try:
            if not self.winfo_exists(): return
            steps = max(1,round(MOTION['control']/16))
            def fade(i=0):
                try:
                    if not self.winfo_exists(): return
                    self.attributes("-alpha", max(0.0, 1.0-i/steps))
                    if i < steps: self.after(16, lambda: fade(i+1))
                    else: tk.Toplevel.destroy(self)
                except (tk.TclError, RuntimeError):
                    try: tk.Toplevel.destroy(self)
                    except tk.TclError: pass
            fade()
        except (tk.TclError, RuntimeError):
            try: tk.Toplevel.destroy(self)
            except tk.TclError: pass

class ThemeManager:
    def __init__(self, root):
        self.root = root
        self.path = _settings_path()
        self.theme = "dark"
        self.font_family = self._load_font()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("theme") in PALETTES: self.theme = data["theme"]
        except (OSError, ValueError, TypeError): pass
        root._hx_theme_manager = self
        self.apply()
    def _load_font(self):
        path = Path(__file__).resolve().parent / "assets" / "InterVariable.ttf"
        if os.name == "nt" and path.is_file():
            try:
                if ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0) > 0:
                    try:
                        families = self.root.tk.call("font", "families")
                        if any(str(x) == "Inter Variable" for x in families): return "Inter Variable"
                    except tk.TclError: pass
            except (AttributeError, OSError): pass
        return "Segoe UI" if os.name == "nt" else "TkDefaultFont"
    @property
    def palette(self): return dict(PALETTES[self.theme])
    @property
    def label(self): return "Тема: HX Noire " + ("Dark" if self.theme == "dark" else "Light")
    def toggle(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"theme": self.theme, "version": 1}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        except OSError: pass
        self.apply()
        return self.palette
    def apply(self):
        p = self.palette
        self.root.configure(bg=p["BG"])
        style = ttk.Style(self.root)
        self.style = style
        style.theme_use("clam")
        font = (self.font_family, 10)
        style.configure(".", background=p["BG"], foreground=p["FG"], fieldbackground=p["PANEL"], font=font)
        style.configure("TFrame", background=p["BG"])
        style.configure("TLabel", background=p["BG"], foreground=p["FG"], font=font)
        style.configure("Muted.TLabel", background=p["BG"], foreground=p["MUTED"])
        style.configure("TButton", background=p["PANEL"], foreground=p["FG"], padding=(11,8), borderwidth=1, relief="flat", font=font)
        style.map("TButton", background=[("pressed",p["RAISED"]),("active",p["HOVER"]),("disabled",p["RAISED"])], foreground=[("disabled",p["DIM"])])
        style.configure("Accent.TButton", background=p["PRIMARY"], foreground=p["ON_PRIMARY"], padding=(12,9), font=(self.font_family,10,"bold"))
        style.map("Accent.TButton", background=[("pressed",p["PRIMARY_HOVER"]),("active",p["PRIMARY_HOVER"]),("disabled",p["BORDER"])], foreground=[("disabled",p["DIM"])])
        style.configure("TEntry", fieldbackground=p["PANEL"], foreground=p["FG"], insertcolor=p["FG"], bordercolor=p["BORDER"], padding=7)
        style.map("TEntry", fieldbackground=[("focus",p["PANEL"])], bordercolor=[("focus",p["ACCENT"])])
        style.configure("TCombobox", fieldbackground=p["PANEL"], foreground=p["FG"], arrowcolor=p["FG"], bordercolor=p["BORDER"], padding=7)
        style.map("TCombobox", fieldbackground=[("readonly",p["PANEL"]),("focus",p["PANEL"])], foreground=[("readonly",p["FG"])], selectbackground=[("readonly",p["PANEL"])], selectforeground=[("readonly",p["FG"])])
        style.configure("TCheckbutton", background=p["BG"], foreground=p["FG"])
        style.map("TCheckbutton", background=[("active",p["BG"])], foreground=[("disabled",p["DIM"])])
        style.configure("Horizontal.TProgressbar", troughcolor=p["PANEL"], background=p["ACCENT"], bordercolor=p["PANEL"], lightcolor=p["ACCENT"], darkcolor=p["ACCENT"])
        style.configure("Treeview", background=p["PANEL"], fieldbackground=p["PANEL"], foreground=p["FG"], bordercolor=p["BORDER"], rowheight=28)
        style.map("Treeview", background=[("selected",p["PRIMARY"])], foreground=[("selected",p["ON_PRIMARY"])])
        try:
            self.root.option_add("*TCombobox*Listbox.background",p["PANEL"])
            self.root.option_add("*TCombobox*Listbox.foreground",p["FG"])
        except tk.TclError: pass
        self.apply_to(self.root)

    @staticmethod
    def _blend(a, b, t):
        try:
            aa=tuple(int(a[i:i+2],16) for i in (1,3,5));bb=tuple(int(b[i:i+2],16) for i in (1,3,5))
            return "#"+"".join(f"{round(x+(y-x)*t):02X}" for x,y in zip(aa,bb))
        except (ValueError,TypeError,IndexError): return b
    def _attach_ttk_button(self, widget):
        original=getattr(widget,"_hx_original_style",None)
        if original is None:
            try: original=widget.cget("style") or "TButton"
            except tk.TclError: original="TButton"
            widget._hx_original_style=original
        p=self.palette
        accent="Accent" in original
        base=p["PRIMARY"] if accent else p["PANEL"]
        hover=p["PRIMARY_HOVER"] if accent else p["HOVER"]
        pressed=p["PRIMARY_HOVER"] if accent else p["RAISED"]
        name=getattr(widget,"_hx_motion_style",None)
        if name is None:
            name="HX_"+re.sub(r"[^A-Za-z0-9_]","_",str(widget))+"_TButton"
            widget._hx_motion_style=name
            widget.configure(style=name)
        self.style.configure(name,background=base,foreground=p["ON_PRIMARY"] if accent else p["FG"],padding=(11,8),borderwidth=1)
        self.style.map(name,background=[("disabled",p["RAISED"])],foreground=[("disabled",p["DIM"])])
        widget._hx_motion_colors=(base,hover,pressed)
        if not motion_enabled() or getattr(widget,"_hx_motion_bound",False): return
        widget._hx_motion_bound=True
        def animate(target,duration):
            if not widget.winfo_exists() or str(widget.instate(["disabled"]))=="True": return
            try:
                if getattr(widget,"_hx_after",None): widget.after_cancel(widget._hx_after)
            except tk.TclError: pass
            current=self.style.lookup(name,"background") or base
            steps=max(1,round(duration/16))
            def tick(i=1):
                if not widget.winfo_exists(): return
                color=self._blend(current,target,min(1,i/steps))
                self.style.configure(name,background=color)
                if i<steps:
                    try: widget._hx_after=widget.after(16,lambda:tick(i+1))
                    except tk.TclError: pass
            tick()
        widget.bind("<Enter>",lambda e:animate(widget._hx_motion_colors[1],MOTION["micro"]),add="+")
        widget.bind("<Leave>",lambda e:animate(widget._hx_motion_colors[0],MOTION["micro"]),add="+")
        widget.bind("<ButtonPress-1>",lambda e:animate(widget._hx_motion_colors[2],MOTION["press"]),add="+")
        widget.bind("<ButtonRelease-1>",lambda e:animate(widget._hx_motion_colors[1],MOTION["press"]),add="+")

    def apply_to(self, widget):
        p = self.palette
        old_dark = {"#050505":p["BG"],"#111111":p["PANEL"],"#161616":p["HEADER"],"#202020":p["RAISED"],"#252525":p["HOVER"],"#343434":p["BORDER"],"#F5F5F5":p["FG"],"#C4C4C4":p["MUTED"],"#777777":p["DIM"],"#DC646E":p["ACCENT"],"#9D404A":p["PRIMARY"],"#AC4953":p["PRIMARY_HOVER"],"#FFFFFF":p["ON_PRIMARY"]}
        old_light = {"#F2F2F2":p["BG"],"#FFFFFF":p["PANEL"],"#E4E4E4":p["RAISED"],"#DCDCDC":p["HOVER"],"#D0D0D0":p["BORDER"],"#171717":p["FG"],"#606060":p["MUTED"],"#929292":p["DIM"]}
        mapping = {**old_dark, **old_light}
        try:
            cls = widget.winfo_class()
            if cls in ("Toplevel","Tk"): widget.configure(bg=p["BG"])
            elif cls in ("Frame","Labelframe"): 
                try: widget.configure(bg=mapping.get(widget.cget("bg"),p["BG"]))
                except tk.TclError: pass
            elif cls == "Label":
                try: widget.configure(bg=mapping.get(widget.cget("bg"),p["BG"]),fg=mapping.get(widget.cget("fg"),p["FG"]))
                except tk.TclError: pass
            elif cls in ("Entry","Listbox","Text"):
                try: widget.configure(bg=p["PANEL"],fg=p["FG"],insertbackground=p["FG"],selectbackground=p["PRIMARY"],selectforeground=p["ON_PRIMARY"])
                except tk.TclError: pass
            elif cls == "Canvas":
                try: widget.configure(bg=p["PANEL"])
                except tk.TclError: pass
            elif cls == "TButton":
                self._attach_ttk_button(widget)
            elif cls == "Button":
                try: widget.configure(bg=mapping.get(widget.cget("bg"),p["PANEL"]),fg=mapping.get(widget.cget("fg"),p["FG"]),activebackground=p["HOVER"],activeforeground=p["FG"])
                except tk.TclError: pass
        except tk.TclError: pass
        try:
            for child in widget.winfo_children(): self.apply_to(child)
        except tk.TclError: pass

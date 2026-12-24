"""Small, offline Shunt mascot for native Tk applications."""
from __future__ import annotations

import ctypes
import os
import tkinter as tk

FRAME_COUNT = 16
FRAME_MS = 200


def motion_enabled():
    """Respect Windows' animation preference; fail closed if it cannot be read."""
    if os.name != "nt":
        return True
    try:
        enabled = ctypes.c_int()
        return bool(ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(enabled), 0) and enabled.value)
    except (AttributeError, OSError):
        return False


def make_shunt(parent, path, background):
    """Return a label or None if the optional image is unavailable."""
    try:
        first = tk.PhotoImage(master=parent, file=str(path), format="gif -index 0")
    except (tk.TclError, OSError):
        return None
    frames = [first]
    if motion_enabled():
        try:
            frames.extend(tk.PhotoImage(master=parent, file=str(path),
                                        format=f"gif -index {i}")
                          for i in range(1, FRAME_COUNT))
        except (tk.TclError, OSError):
            frames = [first]
    label = tk.Label(parent, image=first, bg=background, borderwidth=0,
                     highlightthickness=0, padx=0, pady=0)
    label._shunt_frames = frames  # keep Tcl images alive for the widget lifetime
    if len(frames) == 1:
        return label
    pending = None
    index = 0

    def tick():
        nonlocal pending, index
        pending = None
        if not label.winfo_exists():
            return
        if label.winfo_viewable():
            index = (index + 1) % len(frames)
            label.configure(image=frames[index])
            pending = label.after(FRAME_MS, tick)
        else:
            pending = label.after(1000, tick)

    def stop(event):
        nonlocal pending
        if event.widget is label and pending is not None:
            label.after_cancel(pending)
            pending = None

    label.bind("<Destroy>", stop, add="+")
    pending = label.after(FRAME_MS, tick)
    return label

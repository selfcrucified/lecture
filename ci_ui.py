"""Windows GUI smoke test: layout, advanced settings and file drops."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
import app

root=app.create_root()
try:
    ui=app.App(root)
    root.update()
    assert root.winfo_width()>=690
    assert ui.shunt_label is not None and ui.shunt_label.cget('image'), 'Shunt mascot failed to load'
    assert ui.glossary_profile.get()==app.AUTO
    assert str(ui.exportbtn.cget('state'))=='disabled'
    assert ui.advanced_summary.get().startswith('small')
    assert hasattr(ui.video_field,'drop_target_register')
    assert hasattr(root,'TkdndVersion'), 'TkDND failed to initialize'
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'лекция с пробелом.mp4';file.write_bytes(b'x'*1024)
        assert ui.drop_video(SimpleNamespace(data='{'+str(file)+'}'))=='copy'
        assert Path(ui.video.get()).samefile(file), (ui.video.get(), str(file))
        assert ui.fileinfo.get().endswith('МБ')
        second=Path(tmp)/'лекция 2.mp4';second.write_bytes(b'y')
        assert ui.drop_video(SimpleNamespace(data='{'+str(file)+'} {'+str(second)+'}'))=='copy'
        assert len(ui.batch_files)==2
        assert '2 файлов' in ui.fileinfo.get()
        ui.set_batch([str(file),str(file),str(second)])
        assert len(ui.batch_files)==2
        ui.queue_dialog();root.update()
        queue_windows=[w for w in root.winfo_children() if isinstance(w,app.tk.Toplevel)]
        assert len(queue_windows)==1
        queue_windows[0].destroy()
    ui.advanced_dialog();root.update()
    windows=[w for w in root.winfo_children() if isinstance(w,app.tk.Toplevel)]
    assert len(windows)==1
    windows[0].destroy()
    ui.lock_settings(True)
    assert all(str(w.cget('state'))=='disabled' for w,_ in ui.settings_widgets)
    ui.lock_settings(False)
    assert all(str(w.cget('state'))==s for w,s in ui.settings_widgets)
    root.update()
    print('GUI, default glossary, settings and drag-and-drop OK')
finally:root.destroy()

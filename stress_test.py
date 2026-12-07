"""Synthetic stress tests. Reports measured process-tree RSS and wall time."""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import traceback

import numpy as np
import psutil

import core


MIB = 1024 ** 2


def ff(args):
    subprocess.run([core.ffmpeg(), '-hide_banner', '-loglevel', 'error',
                    '-nostdin', '-y', *args], check=True, timeout=1200)


def colors(path, width, height, span):
    # A low-frame-rate synthetic lecture; not a high-bitrate camera recording.
    args = []
    for color in ('white', 'blue', 'red'):
        args += ['-f', 'lavfi', '-i', f'color={color}:s={width}x{height}:r=1:d={span}']
    args += ['-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=16000:duration={3*span}',
             '-filter_complex_threads', '2', '-filter_complex', '[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]',
             '-map', '[v]', '-map', '3:a', '-c:v', 'libx264', '-preset', 'ultrafast',
             '-threads', '2', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '32k',
             str(path)]
    ff(args)


def many_slides(path, count=350):
    # Nine binary cells encode slide numbers. Even a single changed cell
    # occupies more than the default detector's minimum changed area.
    raw = path.with_suffix('.rgb')
    try:
        with raw.open('wb') as f:
            for i in range(count):
                frame = np.zeros((180, 320, 3), dtype=np.uint8)
                for bit in range(9):
                    y, x = divmod(bit, 3)
                    if i & (1 << bit):
                        frame[y*60:(y+1)*60, x*106:(x+1)*106] = 255
                for _ in range(3):
                    f.write(frame.tobytes())
        ff(['-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size', '320x180',
            '-framerate', '1', '-i', str(raw), '-an', '-c:v', 'libx264',
            '-preset', 'ultrafast', '-threads', '2', '-pix_fmt', 'yuv420p', str(path)])
    finally:
        raw.unlink(missing_ok=True)


def measured(fn):
    parent = psutil.Process()
    done = threading.Event()
    peak = [0]
    samples = [0]
    def sample():
        while not done.is_set():
            rss = 0
            for proc in [parent, *parent.children(recursive=True)]:
                try:
                    rss += proc.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            peak[0] = max(peak[0], rss)
            samples[0] += 1
            done.wait(0.1)
    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    t = time.perf_counter()
    try:
        return fn()
    finally:
        done.set()
        thread.join()
        measured.stats = {'seconds': round(time.perf_counter()-t, 3),
                          'peak_tree_rss_mib': round(peak[0]/MIB, 2),
                          'rss_samples': samples[0]}


def run_case(root, case, result):
    source = root / f'{case}.mp4'
    if case == 'long':
        colors(source, 640, 360, 2400)
        expected = [0, 2400, 4800]
        duration = 7200
        opt = core.Options(transcript=False)
    elif case == '4k':
        colors(source, 3840, 2160, 8)
        expected = [0, 8, 16]
        duration = 24
        opt = core.Options(transcript=False, max_width=0)
    else:
        many_slides(source)
        expected = list(range(0, 1050, 3))
        duration = 1050
        opt = core.Options(audio=False, transcript=False)

    result.update({'input_bytes': source.stat().st_size, 'duration_seconds': duration,
                   'source_fps': 1, 'expected_slides': len(expected)})
    def process():
        return core.process(source, root/'results', opt, threading.Event(),
                            lambda *_: None, print)
    try:
        out, status, errors = measured(process)
    finally:
        result['processing'] = measured.stats
    assert status == 'Готово', (status, errors)
    with (out/'slides.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f, delimiter=';'))
    actual = [float(r['seconds']) for r in rows]
    result['actual_slides'] = len(actual)
    assert actual == expected, (actual[:15], actual[-15:], len(actual))
    assert len(list((out/'slides').glob('*.jpg'))) == len(expected)
    # Read the PDF page count without loading the entire PDF.
    with (out/'slides.pdf').open('rb') as f:
        assert f.read(8) == b'%PDF-1.4'
        f.seek(0)
        assert f'/Count {len(expected)} '.encode() in f.read(65536)
    if case == '4k':
        from PIL import Image
        with Image.open(out/'slides'/rows[0]['file']) as im:
            assert im.size == (3840, 2160), im.size
    if opt.audio:
        d = core.audio_duration(out/'audio.mp3', threading.Event())
        result['audio_duration_seconds'] = d
        assert abs(d-duration) <= 1.5, d
    result['output_bytes'] = sum(p.stat().st_size for p in out.rglob('*') if p.is_file())
    # A complete rerun must preserve all final media files unchanged.
    outputs = [out/'slides.pdf', out/'slides.csv', *sorted((out/'slides').glob('*.jpg'))]
    if opt.audio:
        outputs.append(out/'audio.mp3')
    before = [(p.stat().st_size, p.stat().st_mtime_ns) for p in outputs]
    out2, status2, errors2 = measured(process)
    result['resume'] = measured.stats
    assert (out2, status2) == (out, 'Готово'), errors2
    assert before == [(p.stat().st_size, p.stat().st_mtime_ns) for p in outputs]
    # Guardrail for pathological memory regressions, not a hardware recommendation.
    assert result['processing']['peak_tree_rss_mib'] < 2560, result
    source.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', choices=['long', '4k', 'many', 'all'], default='all')
    parser.add_argument('--output', type=Path, default=Path('stress-output'))
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    report = {'platform': os.name, 'python': __import__('sys').version,
              'memory_total_mib': round(psutil.virtual_memory().total/MIB),
              'rss_note': 'Sampled sum of parent and descendant RSS; shared pages may be counted twice.',
              'cases': []}
    for case in ('long', '4k', 'many') if args.case == 'all' else (args.case,):
        result = {'case': case}
        report['cases'].append(result)
        try:
            run_case(root, case, result)
            result['status'] = 'pass'
        except Exception:
            result['status'] = 'fail'
            result['error'] = traceback.format_exc()
            print(result['error'])
        finally:
            (root/'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
            print(json.dumps(result, ensure_ascii=False))
    if any(r['status'] != 'pass' for r in report['cases']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

"""End-to-end CI smoke test using real Faster Whisper, no mock."""
import re
import subprocess
import sys
import threading
from pathlib import Path
import core


def main():
    audio = Path(sys.argv[1]).resolve(strict=True)
    root = Path('ci-output').resolve()
    root.mkdir(exist_ok=True)
    video = root / 'speech-video.mp4'
    subprocess.run([core.ffmpeg(), '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=white:s=640x360:r=5',
                    '-i', str(audio), '-shortest', '-c:v', 'libx264', '-threads', '2',
                    '-c:a', 'aac', str(video)], check=True, timeout=120)
    out, status, errors = core.process(video, root / 'results',
        core.Options(model='tiny', language='en', device='cpu', terms=('fish','biology','gills')),
        threading.Event(), lambda *_: None, print)
    assert status == 'Готово', (status, errors)
    for name in ('slides.pdf', 'slides.csv', 'audio.mp3', 'lecture.srt', 'lecture.txt'):
        assert core.valid(out / name), name
    srt = (out / 'lecture.srt').read_text(encoding='utf-8')
    assert re.search(r'\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}', srt), srt
    assert len(set(re.findall(r'\b(?:fish|water|biology|lecture|speech|recognition|gills)\b', srt.lower()))) >= 2, srt
    print('Real Whisper smoke test passed:', srt)


if __name__ == '__main__':
    main()

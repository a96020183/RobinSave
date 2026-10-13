"""Audit the delivered MP4: duration, format, full decode, loudness, and a contact sheet."""
import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / 'work' / 'video2'
movie = ROOT / 'submission' / 'RobinSave_StageI_Demo_EN.mp4'
FF = imageio_ffmpeg.get_ffmpeg_exe()
probe = subprocess.run([FF, '-i', str(movie)], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', probe)
seconds = round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 2)
assert seconds < 180, seconds
assert '1920x1080' in probe and 'Audio: aac' in probe and 'Video: h264' in probe
decode = subprocess.run([FF, '-v', 'error', '-i', str(movie), '-f', 'null', '-'], capture_output=True)
assert decode.returncode == 0 and not decode.stderr, decode.stderr[:500]
vol = subprocess.run([FF, '-i', str(movie), '-af', 'volumedetect', '-vn', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
mean_db = float(re.search(r'mean_volume: (-?[\d.]+) dB', vol).group(1))
max_db = float(re.search(r'max_volume: (-?[\d.]+) dB', vol).group(1))
assert -30 < mean_db < -8 and max_db <= 0.0, (mean_db, max_db)
shots = []
for i in range(12):
    t = seconds * (i + 0.5) / 12
    p = W / f'audit_{i:02}.png'
    subprocess.run([FF, '-y', '-ss', f'{t:.2f}', '-i', str(movie), '-frames:v', '1', str(p)], check=True, capture_output=True)
    shots.append((t, Image.open(p).convert('RGB')))
sheet = Image.new('RGB', (3 * 650 + 10, 4 * 390 + 20), '#e8ece6')
d = ImageDraw.Draw(sheet)
for i, (t, im) in enumerate(shots):
    x, y = 10 + (i % 3) * 650, 10 + (i // 3) * 390
    sheet.paste(im.resize((640, 360)), (x, y))
    d.text((x, y + 364), f'{int(t // 60)}:{int(t % 60):02d}', fill='#18332f')
sheet.save(W / 'video_contact_sheet.png')
report = {'actual_duration_seconds': seconds, 'under_180_seconds': True, 'dimensions': '1920x1080', 'video_codec': 'H264',
          'audio_codec': 'AAC', 'full_decode_passed': True, 'mean_volume_db': mean_db, 'max_volume_db': max_db,
          'contact_sheet_frames': len(shots), 'synthetic_voices': True, 'participant_or_NPU_result': False}
(ROOT / 'evaluation' / 'results' / 'video_render_audit.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))

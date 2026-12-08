"""Encoder calibration set from public Taiwanese speech (TaigiSpeech train split + Common Voice nan-tw), in place of
hailo-whisper's LibriSpeech English. No recording of our own participants is used.
Run from the hailo-whisper copy dir with whisper_env. Writes conversion/optimization/base/encoder_calib_set_base_5s.npy
in the same NHWC layout hailo-whisper's own builder writes (preprocess(..., is_nhwc=True))."""
import json, random, sys
import numpy as np
import whisper
from common.preprocessing import preprocess
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1024
import os
WIN = int(os.environ.get('WIN', '5'))
random.seed(5)
rows = [json.loads(l) for l in open('/root/planb/data/teacher_labels.jsonl', encoding='utf-8')]
taigi = [r for r in rows if r['src'] == 'taigispeech' and r['split'] == 'train']
cv = [r for r in rows if r['src'] == 'cv15']
pick = random.sample(taigi, min(len(taigi), N // 2)) + random.sample(cv, N - min(len(taigi), N // 2))
out = []
for r in pick:
    a = whisper.load_audio(r['path'])
    nz = np.where(np.abs(a) > 0.01)[0]
    if len(nz):
        a = a[max(0, nz[0] - 1600): nz[-1] + 1600]
    out.append(preprocess(a, is_nhwc=True, chunk_length=WIN)[0])
arr = np.concatenate(out, axis=0).astype(np.float32)
np.save(f'conversion/optimization/base/encoder_calib_set_base_{WIN}s.npy', arr)
print('calib', arr.shape)

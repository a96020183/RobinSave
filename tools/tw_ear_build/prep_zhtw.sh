#!/bin/bash
. /root/planb/venv/bin/activate
D=/root/planb/data/cv15_zh_tw
mkdir -p $D/mp3 && tar -xf $D/audio/zh-TW/train/zh-TW_train_0.tar -C $D/mp3
python - <<'PY'
import csv, json, glob, os, re
D = '/root/planb/data/cv15_zh_tw'
files = {os.path.basename(p): p for p in glob.glob(D + '/mp3/**/*.mp3', recursive=True)}
import soundfile  # noqa
import librosa
n = 0
with open(D + '/transcript/zh-TW/train.tsv', encoding='utf-8') as f, open('/root/planb/data/zh_rows.jsonl', 'w', encoding='utf-8') as out:
    for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
        p = files.get(r['path'])
        t = (r.get('sentence') or '').strip()
        if not p or not t or re.search(r'[A-Za-z]{4,}', t):
            continue
        secs = round(librosa.get_duration(path=p), 2)
        out.write(json.dumps({'path': p, 'src': 'cvzh', 'split': 'train', 'teacher': t, 'secs': secs}, ensure_ascii=False) + '\n'); n += 1
print('zh rows', n, 'files', len(files))
PY

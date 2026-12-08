"""Teacher labels (Breeze-ASR-26, Mandarin characters) for all Taiwanese training audio. Resumable; writes JSONL."""
import json, os, glob, tarfile, time
from faster_whisper import WhisperModel
OUT = '/root/planb/data/teacher_labels.jsonl'
done = set()
if os.path.exists(OUT):
    for line in open(OUT, encoding='utf-8'):
        done.add(json.loads(line)['path'])
items = []
for split in ('train', 'val', 'test'):
    meta = {}
    mf = f'/root/planb/data/taigispeech/data/{split}/metadata.jsonl'
    if os.path.exists(mf):
        for line in open(mf, encoding='utf-8'):
            m = json.loads(line); meta[os.path.basename(m.get('file_name', m.get('audio', '')))] = m
    for f in sorted(glob.glob(f'/root/planb/data/taigispeech/data/{split}/audio/*.wav')):
        b = os.path.basename(f); items.append({'path': f, 'src': 'taigispeech', 'split': split, 'speaker': b.split('_')[0], 'intent': (meta.get(b) or {}).get('intent')})
cvdir = '/root/planb/data/cv15_nan_tw'
os.makedirs(cvdir + '/mp3', exist_ok=True)
for t in glob.glob(cvdir + '/audio/nan-tw/*/*.tar'):
    with tarfile.open(t) as tf:
        for m in tf.getmembers():
            if m.isfile() and not os.path.exists(cvdir + '/mp3/' + os.path.basename(m.name)):
                m.name = os.path.basename(m.name); tf.extract(m, cvdir + '/mp3')
import csv
for split in ('validated',):
    with open(f'{cvdir}/transcript/nan-tw/{split}.tsv', encoding='utf-8') as fh:
        for r in csv.DictReader(fh, delimiter='\t'):
            f = f"{cvdir}/mp3/{r['path']}"
            if os.path.exists(f):
                items.append({'path': f, 'src': 'cv15', 'split': split, 'speaker': r['client_id'][:12], 'cv_text': r['sentence'], 'age': r.get('age')})
cv27 = '/root/planb/data/cv27/cv-corpus-27.0-2026-09-11/nan-tw'  # Common Voice 27.0 (CC0), 12-01: only clips CV15 did not have
if os.path.exists(cv27 + '/validated.tsv'):
    seen = {os.path.basename(i['path']) for i in items}
    with open(cv27 + '/validated.tsv', encoding='utf-8') as fh:
        for r in csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['path'] not in seen and os.path.exists(f"{cv27}/clips/{r['path']}"):
                items.append({'path': f"{cv27}/clips/{r['path']}", 'src': 'cv27', 'split': 'validated', 'speaker': r['client_id'][:12],
                              'cv_text': r['sentence'], 'age': r.get('age')})
print('items', len(items), 'todo', sum(i['path'] not in done for i in items), flush=True)
m = WhisperModel('/root/planb/models/breeze26-ct2', device='cuda', compute_type='int8_float16')
t0 = time.time(); n = 0
with open(OUT, 'a', encoding='utf-8') as fo:
    for it in items:
        if it['path'] in done: continue
        segs, info = m.transcribe(it['path'], language='zh', beam_size=5, condition_on_previous_text=False)
        it['teacher'] = ''.join(s.text for s in segs).strip(); it['secs'] = round(info.duration, 2)
        fo.write(json.dumps(it, ensure_ascii=False) + '\n'); n += 1
        if n % 200 == 0: print(n, 'labelled', round(time.time() - t0), 's', flush=True)
print('DONE', n, round(time.time() - t0), 's')

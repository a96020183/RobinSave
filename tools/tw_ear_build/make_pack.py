"""Bundle a compiled Whisper pair into the folder tools/hailo_whisper_hef.py reads (runs in WSL, hailo-whisper venv).
Usage: make_pack.py <encoder.hef> <decoder.hef> <decoder.har or ''> <token_embedding.npy> <onnx_add_input.npy> <out_dir> <note>"""
import json, shutil, sys
from pathlib import Path
import numpy as np
enc, dec, dec_har, emb, add, out, note = sys.argv[1:8]
out = Path(out); out.mkdir(parents=True, exist_ok=True)
A = Path('/root/planb/hailo-whisper/third_party/whisper/whisper/assets')
shutil.copy(enc, out / 'encoder.hef'); shutil.copy(dec, out / 'decoder.hef')
np.save(out / 'token_embedding.npy', np.load(emb).astype(np.float16))  # 51865x512: fp16 halves the push, exact enough for a lookup
np.save(out / 'onnx_add_input.npy', np.load(add).astype(np.float32))
with np.load(A / 'mel_filters.npz') as f:
    np.save(out / 'mel_80.npy', f['mel_80'].astype(np.float32))
shutil.copy(A / 'multilingual.tiktoken', out / 'multilingual.tiktoken')
outputs = []
if dec_har:
    from hailo_sdk_client import ClientRunner
    hn = ClientRunner(har=dec_har).get_hn()
    for name, l in hn['layers'].items():
        if l.get('type') == 'output_layer':
            outputs.append({'name': name, 'original_names': l.get('original_names'), 'input': l.get('input'),
                            'shape': l.get('input_shapes')})
import os
cfg = {'window_s': int(os.environ.get('WIN', '5')), 'decoder_seq': 24, 'prefix': [50258, 50260, 50359, 50363],
       'prefix_note': 'SOT <|zh|> <|transcribe|> <|notimestamps|>', 'note': note, 'decoder_outputs': outputs}
(out / 'pack.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(cfg, ensure_ascii=False, indent=1)[:2000])
print({p.name: p.stat().st_size for p in out.iterdir()})

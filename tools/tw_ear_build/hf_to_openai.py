"""HF Whisper checkpoint -> openai-whisper .pt (what hailo-whisper's export loads).
Usage: hf_to_openai.py <hf_dir|openai/whisper-base> <out.pt> [--selftest]
--selftest converts the stock HF whisper-base and checks every tensor equals ~/.cache/whisper/base.pt.
The encoder's positional embedding is left out on purpose: hailo-whisper's patched model recomputes sinusoids for
the short window (and our training froze the sliced sinusoids, so they are identical)."""
import re, sys
from pathlib import Path
import torch
from transformers import WhisperForConditionalGeneration

src, out = sys.argv[1], sys.argv[2]
stock = torch.load(Path.home() / '.cache/whisper/base.pt', map_location='cpu')
sd = WhisperForConditionalGeneration.from_pretrained(src).model.state_dict()
SUB = [(r'^encoder\.layer_norm\.', 'encoder.ln_post.'), (r'^decoder\.layer_norm\.', 'decoder.ln.'),
       (r'^decoder\.embed_tokens\.weight$', 'decoder.token_embedding.weight'),
       (r'^decoder\.embed_positions\.weight$', 'decoder.positional_embedding'),
       (r'\.layers\.', '.blocks.'), (r'\.self_attn_layer_norm\.', '.attn_ln.'), (r'\.encoder_attn_layer_norm\.', '.cross_attn_ln.'),
       (r'\.final_layer_norm\.', '.mlp_ln.'), (r'\.self_attn\.', '.attn.'), (r'\.encoder_attn\.', '.cross_attn.'),
       (r'\.q_proj\.', '.query.'), (r'\.k_proj\.', '.key.'), (r'\.v_proj\.', '.value.'), (r'\.out_proj\.', '.out.'),
       (r'\.fc1\.', '.mlp.0.'), (r'\.fc2\.', '.mlp.2.')]
new = {}
for k, v in sd.items():
    if k == 'encoder.embed_positions.weight':
        continue
    for a, b in SUB:
        k = re.sub(a, b, k)
    new[k] = v.detach().clone().float()
want = {k: v for k, v in stock['model_state_dict'].items() if k != 'encoder.positional_embedding'}
missing, extra = set(want) - set(new), set(new) - set(want)
assert not missing and not extra, (sorted(missing)[:5], sorted(extra)[:5])
for k in want:
    assert tuple(want[k].shape) == tuple(new[k].shape), (k, want[k].shape, new[k].shape)
if '--selftest' in sys.argv:
    worst = max((new[k] - want[k].float()).abs().max().item() for k in want)
    print('selftest max abs diff', worst)
    assert worst < 1e-3, worst
new['encoder.positional_embedding'] = stock['model_state_dict']['encoder.positional_embedding']  # sinusoids, unchanged
torch.save({'dims': stock['dims'], 'model_state_dict': new}, out)
print('wrote', out, len(new), 'tensors')

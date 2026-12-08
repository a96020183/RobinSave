"""Fine-tune openai/whisper-base on Taiwanese speech -> Mandarin characters, with the SAME window the chip runs.
hailo-whisper exports base with a 5 s window (encoder sees 500 mel frames, 250 positions, sinusoids) and a 24-token decoder.
Training at 30 s padding and deploying at 5 s is a mismatch, so here:
  - audio is silence-trimmed (the app's VAD does this), then padded/cut to WIN seconds; log-mel is normalised over that window
  - the encoder keeps only the first WIN*50 positions, frozen (the export recomputes sinusoids, so they must not train)
  - labels are SOT zh transcribe notimestamps + text + EOT, and must fit the decoder (<= SEQ tokens after SOT)
  - clips longer than WIN + 0.3 s are dropped (cutting them would cut the label too)
Env: WIN (5 or 10), SEQ (24), EPOCHS (8). Output /root/planb/ckpt/<run>/final."""
import json, os, random, re, sys
import numpy as np, torch, librosa
from transformers import WhisperProcessor, WhisperForConditionalGeneration, Seq2SeqTrainer, Seq2SeqTrainingArguments
RUN = sys.argv[1] if len(sys.argv) > 1 else 'w5_v1'
WIN = int(os.environ.get('WIN', '5'))
SEQ = int(os.environ.get('SEQ', '24'))
random.seed(17)
proc = WhisperProcessor.from_pretrained('openai/whisper-base', language='zh', task='transcribe')
tok = proc.tokenizer
rows = [json.loads(l) for l in open('/root/planb/data/teacher_labels.jsonl', encoding='utf-8')]
EXTRA = os.environ.get('EXTRA', '')  # e.g. /root/planb/data/zh_rows.jsonl: Mandarin with human transcripts, against forgetting
if EXTRA:
    ex = [json.loads(l) for l in open(EXTRA, encoding='utf-8')]
    random.shuffle(ex)
    rows += ex[:int(os.environ.get('EXTRA_N', '7000'))]


def ok(r):
    t = (r.get('teacher') or '').strip()
    if not t or r.get('secs', 99) > WIN + 0.3 or re.search(r'[A-Za-z]{4,}', t):
        return False
    if len(tok(t).input_ids) - 1 > SEQ:  # minus SOT; the rest (prefix + text + EOT) must fit the decoder
        return False
    return not (r['src'] == 'taigispeech' and r['split'] != 'train')  # held-out elder speakers stay out


train = [r for r in rows if ok(r)]
dev = [r for r in rows if r['src'] == 'taigispeech' and r['split'] == 'val' and (r.get('teacher') or '').strip()
       and r.get('secs', 99) <= WIN + 0.3][:150]
# older speakers are the point: show each TaigiSpeech clip (public corpus) twice per epoch
train = train + [r for r in train if r['src'] == 'taigispeech'] * (int(os.environ.get('TAIGI_X', '2')) - 1)
random.shuffle(train)
print('WIN', WIN, 'SEQ', SEQ, 'train', len(train), 'taigi(xN)', sum(r['src'] == 'taigispeech' for r in train),
      'cv', sum(r['src'] == 'cv15' for r in train), 'zh', sum(r['src'] == 'cvzh' for r in train), 'dev', len(dev), flush=True)

model = WhisperForConditionalGeneration.from_pretrained('openai/whisper-base')
enc = model.model.encoder
pos = enc.embed_positions.weight.data[:WIN * 50].clone()
enc.embed_positions = torch.nn.Embedding(WIN * 50, pos.shape[1])
enc.embed_positions.weight.data.copy_(pos)
enc.embed_positions.requires_grad_(False)
model.config.max_source_positions = WIN * 50
enc.config.max_source_positions = WIN * 50
model.generation_config.language = 'zh'; model.generation_config.task = 'transcribe'; model.generation_config.forced_decoder_ids = None


def window(a):
    a, _ = librosa.effects.trim(a, top_db=35)
    return a[:WIN * 16000]


def feats(a):
    return proc.feature_extractor(a, sampling_rate=16000, padding='max_length', max_length=WIN * 16000,
                                  truncation=True).input_features[0]


class DS(torch.utils.data.Dataset):
    def __init__(self, rs, aug):
        self.rs, self.aug = rs, aug

    def __len__(self):
        return len(self.rs)

    def __getitem__(self, i):
        r = self.rs[i]
        a, _ = librosa.load(r['path'], sr=16000, mono=True)
        if self.aug:
            if random.random() < 0.5:
                a = a * random.uniform(0.5, 1.5)  # loudness
            if random.random() < 0.3:
                a = a + np.random.randn(len(a)).astype(np.float32) * random.uniform(0.001, 0.01)  # room noise
            if random.random() < 0.3:
                a = librosa.effects.time_stretch(a, rate=random.uniform(0.85, 1.1))  # older speakers talk more slowly
        return {'input_features': feats(window(a)), 'labels': tok(r['teacher']).input_ids}


def collate(b):
    f = torch.tensor(np.stack([x['input_features'] for x in b]))
    labs = tok.pad([{'input_ids': x['labels']} for x in b], return_tensors='pt')
    l = labs['input_ids'].masked_fill(labs.attention_mask.ne(1), -100)
    if (l[:, 0] == tok.convert_tokens_to_ids('<|startoftranscript|>')).all():
        l = l[:, 1:]
    return {'input_features': f, 'labels': l}


args = Seq2SeqTrainingArguments(
    output_dir=f'/root/planb/ckpt/{RUN}', per_device_train_batch_size=32, gradient_accumulation_steps=1,
    learning_rate=float(os.environ.get('LR', '3e-5')), warmup_steps=200, num_train_epochs=float(os.environ.get('EPOCHS', '8')), fp16=True,
    eval_strategy='steps', eval_steps=300, save_steps=300, save_total_limit=2, logging_steps=50,
    per_device_eval_batch_size=32, predict_with_generate=False, dataloader_num_workers=int(os.environ.get('WORKERS', '2')),
    report_to=[], load_best_model_at_end=True, metric_for_best_model='eval_loss')
tr = Seq2SeqTrainer(model=model, args=args, train_dataset=DS(train, True), eval_dataset=DS(dev, False), data_collator=collate)
tr.train()
tr.save_model(f'/root/planb/ckpt/{RUN}/final'); proc.save_pretrained(f'/root/planb/ckpt/{RUN}/final')
json.dump({'win': WIN, 'seq': SEQ, 'train': len(train), 'dev': len(dev), 'log': tr.state.log_history},
          open(f'/root/planb/ckpt/{RUN}/final/train_info.json', 'w'), ensure_ascii=False, indent=1)
print('TRAIN_DONE', flush=True)

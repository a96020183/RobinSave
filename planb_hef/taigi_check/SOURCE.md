# taigi_check: 60 public Taiwanese clips

- Audio: TaigiSpeech test split, 6 speakers x 10 clips, resampled to 16 kHz mono PCM16.
  https://huggingface.co/datasets/TaigiSpeech/TaigiSpeech — CC BY 4.0. Paper: arXiv:2603.21478.
- `refs.json` -> `teacher`: Mandarin characters written by Breeze-ASR-26 (Apache-2.0), not human transcripts.
- `refs.json` -> `desktop_v3`: our fine-tuned Whisper-Base w10_v3 on the desktop GPU (unquantized), same 10 s window.
- None of these speakers is in our training data.

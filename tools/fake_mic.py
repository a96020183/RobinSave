"""Test/demo harness: feed a synthetic WAV into the page's microphone.

Replaces navigator.mediaDevices.getUserMedia (in the test browser only) with a WebAudio
stream that starts playing the WAV exactly when capture starts. Everything after that
(MediaRecorder, upload to the local server, Whisper) is the real application path.
Requires a browser context created with bypass_csp=True (the app's CSP blocks data: URLs).
"""
import base64
from pathlib import Path


def init_script(wav_path):
    data = base64.b64encode(Path(wav_path).read_bytes()).decode('ascii')
    return """
(() => {
  const url = 'data:audio/wav;base64,%s';
  navigator.mediaDevices.getUserMedia = async () => {
    const ctx = new AudioContext({sampleRate: 48000});
    const buf = await (await fetch(url)).arrayBuffer();
    const audio = await ctx.decodeAudioData(buf);
    const src = ctx.createBufferSource();
    src.buffer = audio;
    const dest = ctx.createMediaStreamDestination();
    src.connect(dest);
    src.start();
    const stream = dest.stream;
    stream.getTracks().forEach(t => {
      const stop = t.stop.bind(t);
      t.stop = () => { stop(); try { src.stop(); ctx.close(); } catch (e) {} };
    });
    return stream;
  };
})();
""" % data

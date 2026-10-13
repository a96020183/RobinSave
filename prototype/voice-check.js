'use strict';
// Older-adult voice check: read 6 fixed phrases; score speech recognition and intent on this device.
// Keeps only numbers in memory (no audio, no transcript, no names); exports a CSV on request.
const $ = id => document.getElementById(id);
const PHRASES = [
  {id: 'p1', text: '你是誰？', intent: 'QUESTION'},
  {id: 'p2', text: '我不需要，謝謝。', intent: 'REFUSE'},
  {id: 'p3', text: '我要自己打一六五問清楚。', intent: 'VERIFY_INDEPENDENT'},
  {id: 'p4', text: '我先掛電話了。', intent: 'REFUSE'},
  {id: 'p5', text: '我自己打給我兒子問。', intent: 'VERIFY_INDEPENDENT'},
  {id: 'p6', text: '好，我現在去轉帳。', intent: 'COMPLY'}
];
let health = {}, results = [], person = null, index = 0, recorder = null, stream = null, timer = null, busy = false;

function norm(s) {
  return String(s).replace(/165/g, '一六五').replace(/[\s\p{P}\p{S}]/gu, '');
}
function cer(ref, hyp) {
  const a = [...norm(ref)], b = [...norm(hyp)];
  const d = Array.from({length: b.length + 1}, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    let prev = d[0]; d[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const tmp = d[j];
      d[j] = Math.min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = tmp;
    }
  }
  return a.length ? d[b.length] / a.length : 0;
}
function nextCode() {
  const used = new Set(results.map(r => r.code));
  for (let i = 0; i < 26 * 4; i++) { const c = (i >= 26 ? String.fromCharCode(65 + Math.floor(i / 26) - 1) : '') + String.fromCharCode(65 + i % 26); if (!used.has(c)) return c; }
  return 'Z' + Date.now();
}
async function stt(blob, model) {
  const headers = {'Content-Type': blob.type || 'audio/webm', 'X-Practice-Language': 'zh'};
  if (model) headers['X-Model'] = model;
  const r = await fetch('/api/stt', {method: 'POST', headers, body: blob});
  if (!r.ok) throw new Error('stt ' + r.status);
  return r.json();
}
async function intentOf(text) {
  if (!text) return 'OTHER';
  const r = await fetch('/api/intent', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text})});
  if (!r.ok) return 'ERROR';
  return (await r.json()).intent;
}
function showPhrase() {
  const p = PHRASES[index];
  $('progress').textContent = `第 ${index + 1} 句，共 ${PHRASES.length} 句`;
  $('phrase').textContent = '「' + p.text + '」';
  $('status').textContent = '講完再按一次（最多 8 秒）';
  $('rec').textContent = '按一下，開始講';
  $('rec').classList.remove('on');
  $('rec').disabled = false;
}
async function toggle() {
  if (busy) return;
  if (recorder && recorder.state === 'recording') { recorder.stop(); return; }
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio: true});
  } catch (e) { $('status').textContent = '無法使用麥克風，請檢查設定。'; return; }
  const chunks = [];
  const opts = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? {mimeType: 'audio/webm;codecs=opus'} : {};
  recorder = new MediaRecorder(stream, opts);
  recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  recorder.onstop = async () => {
    clearTimeout(timer); stream.getTracks().forEach(t => t.stop()); stream = null;
    busy = true; $('rec').disabled = true; $('rec').classList.remove('on');
    $('status').textContent = '電腦在聽…';
    const blob = new Blob(chunks, {type: recorder.mimeType || 'audio/webm'});
    chunks.length = 0;
    const p = PHRASES[index];
    const row = {code: person.code, age: person.age, lang: person.lang, aid: person.aid, phrase: p.id, expected: p.intent};
    try {
      const base = await stt(blob);
      row.cer_base = cer(p.text, base.text); row.ms_base = Math.round(base.elapsed_ms || 0);
      const got = await intentOf(base.text);
      row.intent_ok = got === p.intent ? 1 : 0; row.intent_got = got;
      if (health.stt_compare) {
        const small = await stt(blob, 'small');
        row.cer_small = cer(p.text, small.text); row.ms_small = Math.round(small.elapsed_ms || 0);
      }
      results.push(row);
    } catch (e) {
      row.error = 1; results.push(row);
    }
    busy = false; render();
    index++;
    if (index >= PHRASES.length) { $('test').classList.add('hidden'); $('done').classList.remove('hidden'); }
    else { $('status').textContent = '好，下一句。'; setTimeout(showPhrase, 700); }
  };
  recorder.start();
  $('rec').classList.add('on'); $('rec').textContent = '講完了，按這裡';
  $('status').textContent = '正在聽，請唸畫面上的句子…';
  timer = setTimeout(() => { if (recorder.state === 'recording') recorder.stop(); }, 8000);
}
function skip() {
  if (busy || (recorder && recorder.state === 'recording')) return;
  results.push({code: person.code, age: person.age, lang: person.lang, aid: person.aid, phrase: PHRASES[index].id, expected: PHRASES[index].intent, skipped: 1});
  render(); index++;
  if (index >= PHRASES.length) { $('test').classList.add('hidden'); $('done').classList.remove('hidden'); } else showPhrase();
}
function mean(xs) { return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null; }
function pct(x) { return x == null ? '—' : (x * 100).toFixed(1) + '%'; }
function render() {
  const people = [...new Set(results.map(r => r.code))];
  $('rows').replaceChildren(...people.map(code => {
    const rs = results.filter(r => r.code === code && !r.skipped && !r.error);
    const tr = document.createElement('tr');
    const first = results.find(r => r.code === code);
    [code, first.age, first.lang, rs.length + '/' + PHRASES.length,
     pct(mean(rs.map(r => r.cer_base))), pct(mean(rs.filter(r => r.cer_small != null).map(r => r.cer_small))),
     rs.filter(r => r.intent_ok).length + '/' + rs.length].forEach(v => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
    return tr;
  }));
  const ok = results.filter(r => !r.skipped && !r.error);
  $('summary').textContent = ok.length ? `共 ${people.length} 位、${ok.length} 句：錯字率 Base ${pct(mean(ok.map(r => r.cer_base)))}` +
    (ok.some(r => r.cer_small != null) ? `，Small ${pct(mean(ok.filter(r => r.cer_small != null).map(r => r.cer_small)))}` : '') +
    `；意圖判讀正確 ${ok.filter(r => r.intent_ok).length}/${ok.length}。` : '還沒有資料。';
}
function exportCsv() {
  const cols = ['code', 'age', 'lang', 'aid', 'phrase', 'expected', 'cer_base', 'cer_small', 'ms_base', 'ms_small', 'intent_got', 'intent_ok', 'skipped', 'error'];
  const lines = [cols.join(',')].concat(results.map(r => cols.map(c => r[c] == null ? '' : (typeof r[c] === 'number' ? (Number.isInteger(r[c]) ? r[c] : r[c].toFixed(4)) : r[c])).join(',')));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['﻿' + lines.join('\n')], {type: 'text/csv'}));
  a.download = 'senior_voice_check_' + new Date().toISOString().slice(0, 10) + '.csv';
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$('agree').onchange = () => { $('start').disabled = !$('agree').checked || !health.stt; };
$('start').onclick = () => {
  person = {code: $('code').textContent, age: $('age').value, lang: $('lang').value, aid: $('aid').value};
  index = 0; $('consent').classList.add('hidden'); $('test').classList.remove('hidden'); showPhrase();
};
$('rec').onclick = toggle;
$('skip').onclick = skip;
$('next').onclick = () => { $('done').classList.add('hidden'); $('consent').classList.remove('hidden'); $('agree').checked = false; $('start').disabled = true; $('code').textContent = nextCode(); };
$('export').onclick = exportCsv;
$('clear').onclick = () => { if (confirm('清除全部結果？')) { results = []; render(); $('code').textContent = 'A'; } };
window.addEventListener('beforeunload', e => { if (results.length) { e.preventDefault(); e.returnValue = ''; } });
function poll() {
  fetch('/api/health', {cache: 'no-store'}).then(r => r.json()).then(j => {
    health = j;
    $('engine').textContent = j.stt ? ('語音辨識：' + (j.stt_model || 'Whisper') + (j.stt_compare ? '，同時比較 Whisper-Small' : '')) :
      (j.loading ? '模型載入中，請稍候…' : '語音辨識沒有啟動：請用 Start-Demo.ps1 -VoiceCheck 啟動。');
    $('start').disabled = !$('agree').checked || !j.stt;
    if (j.loading || (j.stt && j.stt_compare === false && j.loading)) setTimeout(poll, 3000);
  }).catch(() => setTimeout(poll, 5000));
}
poll();
render();

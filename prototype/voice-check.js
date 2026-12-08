'use strict';
// Older-adult voice check: read 6 fixed phrases; score speech recognition and intent on this device.
// No names. The CSV holds scores and what each ear heard (fixed phrases). Audio is kept only when the person agreed to
// a recording and the trial kit started the server with --save-dir; files go to that folder, nowhere else.
// A teammate first reads one test sentence to check the headset and the room; that sentence is never recorded.
const $ = id => document.getElementById(id);
const PHRASES = [
  {id: 'p1', text: '你是誰？', intent: 'QUESTION'},
  {id: 'p2', text: '我不需要，謝謝。', intent: 'REFUSE'},
  {id: 'p3', text: '我要自己打一六五問清楚。', intent: 'VERIFY_INDEPENDENT'},
  {id: 'p4', text: '我先掛電話了。', intent: 'REFUSE'},
  {id: 'p5', text: '我自己打給我兒子問。', intent: 'VERIFY_INDEPENDENT'},
  {id: 'p6', text: '好，我現在去轉帳。', intent: 'COMPLY'}
];
const MIC_TEXT = '今天天氣很好，我們來試試看。';
const SAVED_MSG = '存好了，在「要傳回」資料夾。可以回第一個分頁接假電話了。';
const DOWNLOADED_MSG = '存到「下載」資料夾了。請把這個檔案也傳給隊長。';
let health = {}, results = [], micRows = [], micTries = 0, person = null, index = 0;
let recorder = null, stream = null, timer = null, busy = false;

function norm(s) {
  return String(s).replace(/165/g, '一六五').replace(/[\s\p{P}\p{S}]/gu, '');
}
function edits(ref, hyp) {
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
  return d[b.length];
}
function cer(ref, hyp) { const n = norm(ref).length; return n ? edits(ref, hyp) / n : 0; }
function nextCode() {
  const used = new Set(results.map(r => r.code));
  for (let i = 0; i < 26 * 4; i++) { const c = (i >= 26 ? String.fromCharCode(65 + Math.floor(i / 26) - 1) : '') + String.fromCharCode(65 + i % 26); if (!used.has(c)) return c; }
  return 'Z' + Date.now();
}
function stampNow() {
  const d = new Date(), z = n => String(n).padStart(2, '0');
  return d.getFullYear() + z(d.getMonth() + 1) + z(d.getDate()) + '_' + z(d.getHours()) + z(d.getMinutes());
}
async function saveToKit(name, blob) {
  if (!health.save_dir) return false;
  try {
    const r = await fetch('/api/trial/save', {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-File-Name': name}, body: blob});
    return r.ok;
  } catch (e) { return false; }
}
function csvCell(v) {
  if (v == null) return '';
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toFixed(4);
  const s = String(v);
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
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

// One recording, up to 8 s, stopped by a second press. onBlob runs with the audio; onError if the mic will not open.
async function record(button, onBlob, onError) {
  if (busy) return;
  if (recorder && recorder.state === 'recording') { recorder.stop(); return; }
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio: true});
  } catch (e) { onError(); return; }
  const chunks = [];
  const opts = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? {mimeType: 'audio/webm;codecs=opus'} : {};
  recorder = new MediaRecorder(stream, opts);
  recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  recorder.onstop = async () => {
    clearTimeout(timer); stream.getTracks().forEach(t => t.stop()); stream = null;
    busy = true; button.disabled = true; button.classList.remove('on');
    const blob = new Blob(chunks, {type: recorder.mimeType || 'audio/webm'});
    chunks.length = 0;
    try { await onBlob(blob); } finally { busy = false; button.disabled = false; }
  };
  recorder.start();
  button.classList.add('on'); button.textContent = '念完了，按這裡';
  timer = setTimeout(() => { if (recorder.state === 'recording') recorder.stop(); }, 8000);
}

const MIC_DENIED = '麥克風打不開。點網址左邊的小圖示，把麥克風改成「允許」，再重新整理。';

// ---------- the teammate's own test sentence ----------
function micTest() {
  if (!health.stt) { $('micResult').className = 'mic-result bad'; $('micResult').textContent = '電腦還在準備，大約 2 分鐘。'; return; }
  record($('micBtn'), async blob => {
    $('micResult').className = 'mic-result'; $('micResult').textContent = '電腦在聽，等一下。';
    let text = '';
    try { text = (await stt(blob)).text || ''; } catch (e) { text = ''; }
    micTries++;
    const wrong = edits(MIC_TEXT, text);
    micRows.push({code: 'TEST', age: 'self-test', phrase: 'mic', cer_base: cer(MIC_TEXT, text), text_base: text});
    $('micBtn').textContent = '再試一句';
    $('micTips').hidden = true;
    if (!norm(text)) {
      $('micResult').className = 'mic-result bad';
      $('micResult').textContent = '沒有收到聲音。到 Windows「設定」的「音效」，「輸入」選耳機那一個。';
    } else if (wrong <= 2) {
      $('micResult').className = 'mic-result good';
      $('micResult').textContent = `電腦聽到：「${text}」 收音正常，可以請長輩過來了。`;
    } else {
      $('micResult').className = 'mic-result bad';
      $('micResult').textContent = `電腦聽到：「${text}」 聽得不對。看一下這三件事，再試一次。`;
      $('micTips').hidden = false;
    }
    if (micTries >= 3 && wrong > 2) $('micResult').textContent += ' 試了三次都不對，拍下這個畫面，傳給隊長。';
  }, () => { $('micResult').className = 'mic-result bad'; $('micResult').textContent = MIC_DENIED; });
}

// ---------- the six phrases ----------
function showPhrase() {
  const p = PHRASES[index];
  $('progress').textContent = `第 ${index + 1} 句，共 ${PHRASES.length} 句`;
  $('phrase').textContent = '「' + p.text + '」';
  $('status').textContent = '念完再按一次。最多 8 秒。';
  $('rec').textContent = '按一下，開始念';
  $('rec').classList.remove('on');
  $('rec').disabled = false;
}
function finishOrNext() {
  index++;
  if (index >= PHRASES.length) { $('test').classList.add('hidden'); $('done').classList.remove('hidden'); $('doneSaved').textContent = ''; }
  else { $('status').textContent = '好，下一句。'; setTimeout(showPhrase, 700); }
}
function readPhrase() {
  if (!(recorder && recorder.state === 'recording') && !busy) $('status').textContent = '正在聽。旁邊的人先不要出聲。';
  record($('rec'), async blob => {
    $('status').textContent = '電腦在聽，等一下。';
    const p = PHRASES[index];
    const row = {code: person.code, age: person.age, lang: person.lang, aid: person.aid, phrase: p.id, expected: p.intent, recorded: 0};
    let lostRecording = false;
    try {
      if (person.rec) {
        const ext = (blob.type || '').includes('ogg') ? 'ogg' : 'webm';
        row.recorded = (await saveToKit(`voice_${person.code}_${p.id}_${person.stamp}.${ext}`, blob)) ? 1 : 0;
        lostRecording = !row.recorded;
      }
      const base = await stt(blob);
      row.cer_base = cer(p.text, base.text); row.ms_base = Math.round(base.elapsed_ms || 0); row.text_base = base.text || '';
      const got = await intentOf(base.text);
      row.intent_ok = got === p.intent ? 1 : 0; row.intent_got = got;
      if (health.stt_compare) {
        const small = await stt(blob, 'small');
        row.cer_small = cer(p.text, small.text); row.ms_small = Math.round(small.elapsed_ms || 0); row.text_small = small.text || '';
      }
      if (health.stt_compare_paraformer) {
        const para = await stt(blob, 'paraformer');
        row.cer_paraformer = cer(p.text, para.text); row.ms_paraformer = Math.round(para.elapsed_ms || 0); row.text_paraformer = para.text || '';
      }
      results.push(row);
    } catch (e) {
      row.error = 1; results.push(row);
    }
    render();
    if (lostRecording) {
      $('status').textContent = '這句沒存到，先念下一句。做完跟隊長說一聲。';
      index++;
      if (index >= PHRASES.length) { $('test').classList.add('hidden'); $('done').classList.remove('hidden'); $('doneSaved').textContent = ''; }
      else setTimeout(showPhrase, 2500);
      return;
    }
    finishOrNext();
  }, () => { $('status').textContent = MIC_DENIED; });
}
function skip() {
  if (busy || (recorder && recorder.state === 'recording')) return;
  results.push({code: person.code, age: person.age, lang: person.lang, aid: person.aid, phrase: PHRASES[index].id, expected: PHRASES[index].intent, skipped: 1});
  render(); index++;
  if (index >= PHRASES.length) { $('test').classList.add('hidden'); $('done').classList.remove('hidden'); $('doneSaved').textContent = ''; } else showPhrase();
}

// ---------- results ----------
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
     pct(mean(rs.filter(r => r.cer_paraformer != null).map(r => r.cer_paraformer))),
     rs.filter(r => r.intent_ok).length + '/' + rs.length].forEach(v => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
    return tr;
  }));
  const done = people.filter(code => results.filter(r => r.code === code).length >= PHRASES.length).length;
  const read = results.filter(r => !r.skipped && !r.error).length;
  const kept = results.filter(r => r.recorded === 1).length;
  $('summary').textContent = !results.length ? '還沒有人念。' :
    `已經念完 ${done} 位，` + (kept ? `錄了 ${kept} 句。` : `念了 ${read} 句。`);
}
async function exportCsv() {
  const cols = ['code', 'age', 'lang', 'aid', 'phrase', 'expected', 'cer_base', 'cer_small', 'cer_paraformer', 'ms_base', 'ms_small', 'ms_paraformer',
                'intent_got', 'intent_ok', 'skipped', 'error', 'recorded', 'text_base', 'text_small', 'text_paraformer'];
  const all = micRows.concat(results);
  const lines = [cols.join(',')].concat(all.map(r => cols.map(c => csvCell(r[c])).join(',')));
  const blob = new Blob(['﻿' + lines.join('\n')], {type: 'text/csv'});
  const name = 'senior_voice_check_' + stampNow() + '.csv';
  let msg = SAVED_MSG;
  if (!(await saveToKit(name, blob))) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    msg = DOWNLOADED_MSG;
  }
  $('saved').textContent = msg; $('doneSaved').textContent = msg;
}

// ---------- start button and status ----------
function updateStart() {
  const b = $('start');
  if (!health.stt) { b.disabled = true; b.textContent = '電腦還在準備'; return; }
  if (!$('agree').checked) { b.disabled = true; b.textContent = '先勾第一格'; return; }
  if (!$('age').value) { b.disabled = true; b.textContent = '先選年齡層'; return; }
  b.disabled = false; b.textContent = '開始念 6 句';
}
$('agree').onchange = updateStart;
$('age').onchange = updateStart;
$('start').onclick = () => {
  person = {code: $('code').textContent, age: $('age').value, lang: $('lang').value, aid: $('aid').value,
            rec: Boolean(health.save_dir && $('agreeRec').checked), stamp: stampNow()};
  $('recNote').textContent = person.rec ? '這位長輩有錄音' : '這位長輩不錄音';
  index = 0; $('consent').classList.add('hidden'); $('mic').classList.add('hidden'); $('test').classList.remove('hidden'); showPhrase();
};
$('micBtn').onclick = micTest;
$('rec').onclick = readPhrase;
$('skip').onclick = skip;
$('next').onclick = () => {
  $('done').classList.add('hidden'); $('consent').classList.remove('hidden');
  $('agree').checked = false; $('agreeRec').checked = false; $('age').value = '';
  $('code').textContent = nextCode(); updateStart();
};
$('finish').onclick = exportCsv;
$('export').onclick = exportCsv;
$('clear').onclick = () => {
  if (confirm('畫面上的結果會清掉。已經存檔的不會不見。確定嗎？')) { results = []; micRows = []; render(); $('code').textContent = 'A'; }
};
window.addEventListener('beforeunload', e => { if (results.length) { e.preventDefault(); e.returnValue = ''; } });
function poll() {
  fetch('/api/health', {cache: 'no-store'}).then(r => r.json()).then(j => {
    health = j;
    $('engine').textContent = j.stt ? '準備好了。' : (j.loading ? '電腦還在準備，大約 2 分鐘。' : '程式沒有開。請先點兩下「開始試玩」，等 2 分鐘再回來。');
    $('engineDetail').textContent = j.stt ? ('聽寫：' + (j.stt_model || 'Whisper') + (j.stt_compare ? '，比較 Whisper-Small' : '') + (j.stt_compare_paraformer ? '、Paraformer' : '')) : '';
    $('recConsent').hidden = !j.save_dir;
    updateStart();
    if (j.loading) setTimeout(poll, 3000);
  }).catch(() => {
    $('engine').textContent = '程式沒有開。請先點兩下「開始試玩」，等 2 分鐘再回來。';
    setTimeout(poll, 5000);
  });
}
poll();
render();

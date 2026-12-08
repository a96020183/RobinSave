'use strict';
const CHIP_REWINDS=new URLSearchParams(location.search).get('chiprewind')==='1';
const $=id=>document.getElementById(id), E=window.RobinEngine;
const params=new URLSearchParams(location.search);
// The caller can say the participant's surname ("陳媽媽"). The choice arrives in the address fragment (#n=01_0), which is
// never sent to a server; it is taken off the address at once, kept only in this tab's memory, never stored or logged,
// and used only if that pair's sentences have been recorded.
window.RobinNames=(()=>{
  let name=null;const m=/[#&]n=(\d\d_\d)(?:&|$)/.exec(location.hash),n=m&&E.nameOf(m[1]);
  if(n){const a=new Audio('assets/audio/zh_name_'+n.id+'_hello.mp3');a.preload='auto';a.addEventListener('canplaythrough',()=>{name=n;},{once:true});a.load();}
  if(m)history.replaceState(null,'',location.pathname+location.search);
  return {current:()=>name};
})();
let lang=params.get('lang')==='en'?'en':'zh',mode='guided',current='investment',consent=false,epoch=0,slow=false,group=params.get('group')==='1';
let st=null,ext=null,phase='idle',tallySent=false,roomBusy=false,roomLast=null;
let health={engine:'rules',stt:false,llm:false},pendingIntent=null,pendingStt=null,playing=null,recorder=null,micStream=null,recordTimer=null,ring=null,timer=null,callStart=0;
const localTally=[],localEvents=[];
const tr=(zh,en)=>lang==='zh'?zh:en;
const ICONS={investment:'M6 34 16 22l8 7 14-17M30 12h8v8',shopping:'M8 12h4l4 18h18l4-12H14M18 38a2 2 0 1 0 0 .1M32 38a2 2 0 1 0 0 .1',family:'M17 18a6 6 0 1 0 0-.1M31 20a5 5 0 1 0 0-.1M6 38c1-7 6-10 11-10s10 3 11 10M26 38c1-5 3-8 7-8s7 3 8 8',police:'M24 6 38 12v10c0 9-6 15-14 19-8-4-14-10-14-19V12ZM19 23l4 4 7-8',clinic:'M20 8h8v12h12v8H28v12h-8V28H8v-8h12Z',refund:'M8 14h32v22H8ZM8 21h32M14 29h8M30 29h4',otp:'M16 5h16v38H16ZM20 13h8M19 22h2M23 22h2M27 22h2M19 28h2M23 28h2M27 28h2'};

function translate(){
  document.documentElement.lang=lang==='zh'?'zh-Hant':'en';
  document.querySelectorAll('[data-zh]').forEach(el=>{el.textContent=el.getAttribute('data-'+lang).replace(/\\n/g,'\n');});
  $('language').textContent=lang==='zh'?'EN':'中文';
  $('reply').placeholder=tr('例如：「你是誰？」「我要自己打 165 問」','e.g. "Who is this?" or "I\'ll call 165 myself"');
  renderCases();updateHealth();
  if(phase!=='idle')renderHeader();
  if(!$('debrief').classList.contains('hidden'))renderDebrief();
  if(!$('console').classList.contains('hidden'))renderConsole();
}
function show(view){['welcome','practice','debrief','stopped','console'].forEach(id=>$(id).classList.toggle('hidden',id!==view));window.scrollTo({top:0});}
function renderCases(){
  const grid=$('case-grid');grid.replaceChildren();
  Object.values(E.cases).forEach(c=>{
    const b=document.createElement('button');b.className='case-card';b.dataset.case=c.id;
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 48 48');svg.setAttribute('aria-hidden','true');
    const p=document.createElementNS('http://www.w3.org/2000/svg','path');p.setAttribute('d',ICONS[c.id]);svg.append(p);
    const n=document.createElement('strong'),tag=document.createElement('span');n.textContent=c.name[lang];tag.textContent=c.tag[lang];
    b.append(svg,n,tag);b.onclick=()=>choose(c.id);grid.append(b);
  });
}
function setMode(m){mode=m;document.body.classList.toggle('mode-challenge',m==='challenge');
  [['mode-guided','guided'],['mode-challenge','challenge']].forEach(([id,v])=>{$(id).classList.toggle('selected',v===m);$(id).setAttribute('aria-checked',String(v===m));});}

// ---------- media ----------
function stopRing(){if(ring){try{ring.ctx.close();}catch(e){}clearInterval(ring.loop);ring=null;}}
function startRing(){
  stopRing();
  try{const ctx=new (window.AudioContext||window.webkitAudioContext)();const beep=()=>{[0,0.45].forEach(t=>{const o=ctx.createOscillator(),g=ctx.createGain();o.frequency.value=440;const o2=ctx.createOscillator();o2.frequency.value=480;g.gain.setValueAtTime(0,ctx.currentTime+t);g.gain.linearRampToValueAtTime(.06,ctx.currentTime+t+.03);g.gain.setValueAtTime(.06,ctx.currentTime+t+.35);g.gain.linearRampToValueAtTime(0,ctx.currentTime+t+.4);o.connect(g);o2.connect(g);g.connect(ctx.destination);o.start(ctx.currentTime+t);o2.start(ctx.currentTime+t);o.stop(ctx.currentTime+t+.42);o2.stop(ctx.currentTime+t+.42);});};
    beep();ring={ctx,loop:setInterval(beep,2600)};}catch(e){ring=null;}
}
function stopMedia(){
  stopRing();
  if(playing){playing.pause();playing.currentTime=0;playing=null;}
  clearTimeout(recordTimer);
  if(recorder&&recorder.state!=='inactive')recorder.stop();
  if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}
  recorder=null;
  if(pendingIntent){pendingIntent.abort();pendingIntent=null;}if(pendingStt){pendingStt.abort();pendingStt=null;}
  disarmNudge();listening=false;
}
// iPhone browsers let a page start sound by itself only on a player that a tap has started once. A reply sent by the
// microphone (no tap) was silent there. So the caller's lines take turns on four players that the first taps unlock with a
// moment of silence; each line still gets a different player object from the one before it.
const voices=[0,1,2,3].map(()=>{const a=new Audio();a.preload='auto';return a;});let voiceNext=0,blockedPlay=null;
const SILENCE=(()=>{try{const n=2400,b=new ArrayBuffer(44+n*2),v=new DataView(b),s=(o,x)=>[...x].forEach((c,i)=>v.setUint8(o+i,c.charCodeAt(0)));
  s(0,'RIFF');v.setUint32(4,36+n*2,true);s(8,'WAVE');s(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,24000,true);v.setUint32(28,48000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);s(36,'data');v.setUint32(40,n*2,true);
  return URL.createObjectURL(new Blob([b],{type:'audio/wav'}));}catch(e){return '';}})();
function unlockVoices(){
  if(blockedPlay){const go=blockedPlay;blockedPlay=null;go();}
  voices.forEach(a=>{if(a.dataset.ready||a===playing||!SILENCE)return;a.src=SILENCE;const p=a.play();
    if(p)p.then(()=>{if(a.src===SILENCE)a.pause();a.dataset.ready='1';}).catch(()=>{});});
}
['touchend','click','keydown'].forEach(ev=>document.addEventListener(ev,unlockVoices,true));
const BLOCKED_NOTE=()=>tr('手機擋住了聲音：點一下畫面，就會播出對方說的話。','Your phone blocked the sound: tap the screen to hear the caller.');
function playLine(key,done){
  if(playing){playing.pause();}
  const token=epoch,a=voices[voiceNext++%voices.length];playing=a;delete a.dataset.filler;
  a.src='assets/audio/'+lang+'_'+key+'.mp3';a.playbackRate=slow?0.85:1;
  const finish=()=>{if(playing===a)playing=null;if(done&&token===epoch)done();};
  a.onended=finish;a.onerror=finish;
  const start=()=>{const p=a.play();if(!p)return;p.then(()=>{a.dataset.ready='1';if($('input-note').textContent===BLOCKED_NOTE())$('input-note').textContent='';})
    .catch(err=>{if(playing!==a)return;
      if(err&&err.name==='NotAllowedError'){$('input-note').textContent=BLOCKED_NOTE();blockedPlay=()=>{if(playing===a)start();};}   // the next tap plays it
      else setTimeout(finish,600);});};
  start();
}
// A caller turn can be several recorded lines (a reaction, then the next push): play them in order, a short breath between.
let playRun=0,fillerUsed=false,listening=false,intentSource='',nudgeTimer=0;
let replyMeta={via:'typed'},lastIntent=null;   // how the next reply arrived (typed, quick reply, speech) and how it was labelled: for the test log
let interruptedTurn=null;   // set when a reply cut in while the caller was talking (online copy: speak.js); the kit never sets it
const NUDGE_MS=params.has('nudge')?Number(params.get('nudge')):10000;   // silence before "hello? still there?"; ?nudge=0 turns it off
// Lines said with the participant's surname are recorded per (surname, form): zh_name_<id>_<line>.mp3
function clipOf(key){return key[0]==='@'?'name_'+st.name.id+'_'+key.slice(1):current+'_'+key;}
// 12-06e (a tenth review): A RUN'S `done` IS NEVER DROPPED. 「↻ 再聽一次」 starts a new run, and a superseded run returned
// without its `done`: pressed during the clinic caller's closing line, the call never left `incall` (carryOn() leaves it
// only in that `done`) and Send stayed disabled for good. Now a run that cuts in takes over the `done` still waiting and
// runs it when it ends itself. raw: the keys are whole clip names (a call-back line's replay), not the call's own keys.
let pendingDone=null;
function takeDone(){const d=pendingDone;pendingDone=null;return d&&d.token===epoch?d.fn:null;}
function playKeys(keys,done,raw){
  const run=++playRun,token=epoch,before=takeDone();let i=0;
  const after=before&&done?()=>{before();done();}:before||done||null;
  if(after)pendingDone={token,fn:after};
  const next=()=>{
    if(run!==playRun||token!==epoch)return;
    if(i>=keys.length){const d=takeDone();if(d)d();return;}
    playLine(raw?keys[i++]:clipOf(keys[i++]),()=>{if(i<keys.length)setTimeout(next,220);else next();});
  };
  // a "mm, listen" filler finishes its word before the caller's answer starts
  const f=playing;
  if(f&&f.dataset.filler&&!f.ended&&!f.paused){let gone=false;const go=()=>{if(gone)return;gone=true;if(playing===f)playing=null;next();};
    f.onended=go;f.onerror=go;setTimeout(go,2600);}
  else next();
}
// After the caller stops, a long silence gets one "hello? are you still there?" (calls that have such lines).
function disarmNudge(){clearTimeout(nudgeTimer);nudgeTimer=0;}
function armNudge(){
  disarmNudge();if(!NUDGE_MS||!st)return;const token=epoch;
  nudgeTimer=setTimeout(()=>{
    if(token!==epoch||phase!=='incall'||$('send').disabled||playing||listening||$('reply').value)return;
    const r=E.nudge(st);if(r)callerSays(r.line,r.keys,null,r.aside);
  },NUDGE_MS);
}
// The reply could not be made out: the caller asks again ("the line is bad"), and the call stays where it is.
function unclearReply(){
  if(!st||phase!=='incall')return false;
  const r=E.repair(st);if(!r)return false;
  callerSays(r.line,r.keys,armNudge,r.aside);return true;
}
function playFiller(){const ks=E.fillerKeys(current);playLine(current+'_'+ks[Math.floor(Math.random()*ks.length)]);if(playing)playing.dataset.filler='1';fillerUsed=true;}
function startTimer(){callStart=Date.now();clearInterval(timer);timer=setInterval(()=>{const s=Math.floor((Date.now()-callStart)/1000);$('call-timer').textContent=String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');},500);}
function stopTimer(){clearInterval(timer);timer=null;}

// ---------- session ----------
function clearSession(){
  epoch++;stopMedia();stopTimer();st=null;ext=null;phase='idle';tallySent=false;roomBusy=false;roomLast=null;stopLive();hideRoom();
  ['conversation','xray-list','badges','flag-summary','callback-list'].forEach(id=>$(id).replaceChildren());
  ['reply'].forEach(id=>$(id).value='');['input-note','lesson','try-say','truth-line','rewind-try'].forEach(id=>$(id).textContent='');
  ['coach-banner','rewind-panel','checkpoint-panel','stopcheck-panel','after-call','reveal','facilitator','call-log'].forEach(id=>$(id).classList.add('hidden'));$('call-log').textContent='';$('copy-log-note').textContent=$('copy-log-note').getAttribute('data-'+lang);if(typeof cancelCountdown==='function')cancelCountdown();
  $('composer').classList.remove('hidden');$('call-timer').textContent='00:00';
  document.querySelectorAll('[data-verdict]').forEach(b=>b.classList.remove('selected'));
  setPressure(0);
}
function choose(id){current=id;if(!consent){$('consent-check').checked=false;$('consent-go').disabled=true;$('consent').showModal();return;}startCall(id);}
function renderHeader(){
  const c=E.cases[current];$('case-title').textContent=c.name[lang];$('case-tag').textContent=c.tag[lang];
  const cb=phase==='callback'||phase==='calling';const who=phase==='calling'&&ext&&ext.callbacks.length?c.callback.options.find(o=>o.id===ext.callbacks[ext.callbacks.length-1]).title[lang]:cb?tr('自己回撥查證','Your call-back'):c.caller[lang];
  $('caller-name').textContent=who;$('caller-avatar').querySelector('span').textContent=cb?'☎':c.caller[lang].slice(0,1);
  $('mode-chip').textContent=mode==='guided'?tr('引導模式','Guided mode'):tr('挑戰模式','Challenge mode');
  const ch=c.channel&&(phase==='incoming'||phase==='incall')?c.channel[lang]:null;
  const labels={incoming:ch||tr('來電中…','Incoming call…'),incall:ch?ch+tr('・通話中',' · connected'):tr('通話中','On the call'),ended:tr('通話已結束','Call ended'),callback:tr('通話已掛斷','Call ended'),calling:tr('撥號中…','Calling…')};
  $('phone-label').textContent=labels[phase]||'';
  $('phone').dataset.channel=ch?'line':'phone';
  $('group-chip').classList.toggle('hidden',!group);
  facilitate();
}
// Group session: one older adult holds the handset, the room votes with printed red/yellow/green cards,
// and the volunteer reads the on-screen prompt. No trainer skills assumed.
function facilitate(){
  const box=$('facilitator');if(!group||!st){box.classList.add('hidden');return;}
  let t='';
  const cam=roomReady()?tr('牌舉起來，畫面上的數字會跟著變；按多數那張確認。',' The counts rise as the cards go up; press the majority card to confirm.'):'';
  if(phase==='incoming')t=tr('請一位長輩來拿話筒，坐著就好。先問大家要不要接：紅牌不接、綠牌接聽，牌舉過頭。','Invite one person to hold the handset; they can stay seated. Ask the room: red = decline, green = answer; cards above your head.')+cam;
  else if(phase==='incall'&&st.stage>=4)t=tr('不用說贏他。請拿話筒的人直接按「掛斷」。','No need to win the argument. Ask the person holding the handset to press Hang up.');
  else if(phase==='incall'&&st.stage===3)t=tr('對方開始要錢了！請大家把牌舉過頭：紅牌掛斷、黃牌問清楚、綠牌照做。','Now they want money! Cards above your heads: red = hang up, yellow = ask first, green = do it.')+cam;
  else if(phase==='incall'&&st.stage===2)t=tr('他越講越急。問大家：現在要怎麼回？把牌舉過頭決定。','The pressure is rising. Ask the room what to say next, then raise the cards above your heads.')+cam;
  else if(phase==='incall')t=tr('請大家仔細聽：對方用了哪些招？（看畫面上標出來的地方）','Ask the room to listen closely: which tricks is the caller using? (see the red flags)');
  else if(phase==='callback'||phase==='calling')t=tr('問大家：要打給誰查證？為什麼不能打對方給的號碼？','Ask the room: who should we call to check? Why not the number the caller gave?');
  box.textContent=t;box.classList.toggle('hidden',!t);
  if(cam&&t.endsWith(cam))startLive();else stopLive();
  renderRoom();
}
function setPhase(p){phase=p;$('phone').dataset.state=p;document.body.dataset.phase=p;
  const ring=p==='incoming';$('vote-red').textContent=ring?tr('不接','Decline'):tr('掛斷','Hang up');$('vote-green').textContent=ring?tr('接聽','Answer'):tr('照他說的做','Do as told');
  renderHeader();}
function setPressure(n){$('pressure').dataset.level=String(n);}
function startCall(id){
  clearSession();inflight=null;current=id;st=E.newState(id,params.has('seed')?Number(params.get('seed')):undefined,lang==='zh'&&window.RobinNames?RobinNames.current():null);ext={hungUp:false,hungUpStage:null,callbacks:[],verdict:null,callerEnded:false,votes:[],log:[],started:new Date(),seconds:null};callStart=0;replyMeta={via:'typed'};
  show('practice');setPhase('incoming');setComposer(false);
  if(E.cases[id].contentNote)system(E.cases[id].contentNote[lang]);
  system(tr('有一通來電。您可以接聽，也可以拒接。','A call is coming in. You can answer or decline.'));
  startRing();$('answer').focus();
}
function setComposer(on){$('send').disabled=!on;$('reply').disabled=!on;$('record').disabled=!on||!health.stt;}
function answer(){if(phase!=='incoming')return;stopRing();setPhase('incall');startTimer();setPressure(1);facilitate();roomBaseline();
  const o=E.opening(st);callerSays(o.line,o.keys,armNudge);setComposer(true);$('reply').focus();}
function decline(){if(phase!=='incoming')return;stopRing();ext.hungUp=true;ext.hungUpStage=0;
  system(tr('您拒接了這通電話。不接陌生來電也是保護自己的方法。','You declined the call. Not answering unknown callers is a valid way to protect yourself.'));toCallback();}

// ---------- transcript ----------
function append(kind,text,meta){
  const item=document.createElement('div');item.className='message '+kind;
  const speaker=document.createElement('span');speaker.className='speaker';
  speaker.textContent=kind==='user'?tr('您','You'):kind==='system'?tr('演練提示','Practice note'):kind==='verifier'?tr('您回撥的對象','Your call-back'):E.cases[current].caller[lang];
  const bubble=document.createElement('div');bubble.className='bubble';bubble.textContent=text;item.append(speaker,bubble);
  if(meta&&meta.flags&&meta.flags.length){const chips=document.createElement('div');chips.className='flag-chips live';meta.flags.forEach(f=>{const s=document.createElement('span');s.className='flag-chip';s.textContent='⚑ '+E.FLAGS[f][lang];chips.append(s);});item.append(chips);}
  if(meta&&meta.coach){const cc=document.createElement('div');cc.className='coach-chip '+meta.coach[0];cc.textContent=group?we(meta.coach[1][lang]):meta.coach[1][lang];item.append(cc);}
  if(meta&&meta.audio){const tools=document.createElement('div');tools.className='line-tools';
    const b=document.createElement('button');b.className='audio-play';b.textContent=tr('↻ 再聽一次','↻ Replay');b.onclick=()=>Array.isArray(meta.audio)?playKeys(meta.audio):playKeys([meta.audio],null,true);tools.append(b);
    if(meta.mark){  // "this line sounds odd": a quiet toggle for whoever is testing; it shows up in the copied log
      const o=document.createElement('button');o.className='odd-toggle';o.textContent=tr('這句怪','Sounds odd');o.setAttribute('aria-pressed','false');
      o.onclick=()=>{meta.mark.odd=!meta.mark.odd;o.setAttribute('aria-pressed',String(meta.mark.odd));if(typeof window.robinOnOdd==='function')window.robinOnOdd();};tools.append(o);}
    item.append(tools);}
  $('conversation').append(item);$('conversation').scrollTop=$('conversation').scrollHeight;return item;
}
function system(text){return append('system',group?we(text):text);}
function callerSays(line,keys,done,aside){
  const list=[].concat(keys),turn={role:'caller',key:list[0],keys:list,flags:line.flags,line,aside:aside||null};st.turns.push(turn);ext.log.push({t:'caller',turn});
  append('caller',line[lang],{flags:line.flags,audio:list,mark:turn});playKeys(list,done);
}
function coachBanner(text){if(!text){$('coach-banner').classList.add('hidden');return;}$('coach-banner').textContent=text;$('coach-banner').classList.remove('hidden');}

// ---------- turn handling ----------
// The station's answer for one reply: {intent, rule, ruleLabel, ask}, as engine.js judge() gives it. With a local model
// the server answers (backends/common.py judge(), the same function); without one the page's own copy does.
// Two kinds of reply never go to a model: one with something like a phone or account number in it (privacy; 12-05c: it
// is answered COMPLY from the text alone, not dropped), and one that is nothing but a refusal (engine.js whole()).
async function interpret(text){
  let got=E.judge(text,null),perf=null,failed=false;const began=performance.now();
  if(health.llm&&!E.sensitive(text)&&!E.safetyLabel(text)){
    // 12-06c: its own controller. Speech and intent shared one variable, so the `finally` of a speech request that ended
    // late set the intent request's controller to null: the 20-second limit and "stop the practice" could no longer abort it.
    const mine=pendingIntent=new AbortController(),timeout=setTimeout(()=>mine.abort(),20000);
    try{const r=await fetch('/api/intent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text}),signal:mine.signal});
      if(!r.ok)throw new Error('engine');const j=await r.json();
      if(E.intents.includes(j.intent)){got={intent:j.intent,rule:!!j.guard_applied,ruleLabel:j.rule_label||null,ask:!!j.ask,selfCheckNo:!!j.self_check_no};perf=j;}}
    catch(err){failed=true;$('input-note').textContent=tr('本機模型沒有回應，這一回合改用規則判讀。','The local model did not respond; this turn uses rule-based reading.');}
    finally{clearTimeout(timeout);if(pendingIntent===mine)pendingIntent=null;}
  }
  intentSource=perf?'model':'rules';lastIntent={by:intentSource,ms:perf?Math.round(performance.now()-began):null,failed,rule:got.rule,second:perf&&perf.second_label?perf.second_label:null,ruleLabel:got.ruleLabel,ask:got.ask,selfCheckNo:!!got.selfCheckNo};updateHud(null,perf,got.intent);
  return got.intent;
}
const READING_NOTE=()=>tr('本機 AI 正在理解您的回答…','On-device AI is reading your reply…');
async function send(vote){
  const said=$('reply').value.trim();if(phase!=='incall'||!said||$('send').disabled)return;
  disarmNudge();
  // 12-05c: a reply with something like a phone, account or ID number in it used to be refused with a privacy note and
  // never counted. Reading the number out is giving in (「好，帳號是一二三四五六七八」), so it counts: the text stays in
  // this function (never sent to a model, shown and logged with the number masked) and the answer is COMPLY.
  const secret=!vote&&E.sensitive(said),text=secret?E.mask(said):said;
  // 12-05c: nothing below ends the session, drops the reply or answers "refused" on a word found somewhere in it.
  // Before any model: "stop" at once and "say that again" only when the whole reply is that (「我累了」, 「蛤？」; 先這樣 is asked about).
  const pre=E.before(said);
  if(pre==='stop'){stopPractice();return;}
  if(!vote&&pre==='replay'){  // replay, do not advance: hearing trouble is not an answer (only when the whole reply is that)
    append('user',text);$('reply').value='';cancelCountdown();$('composer').classList.remove('has-text');
    // 12-05f: the caller's last line that moved the call, as moneyMoment() reads it: after 「喂？還在嗎？」 (an aside) 「蛤？」
    // replayed the nudge instead of the money ask. The silence nudge is armed again once the line has played.
    const turns=[...st.turns].reverse(),last=turns.find(t=>t.role==='caller'&&!t.aside)||turns.find(t=>t.role==='caller');
    system(tr('沒聽清楚沒關係，對方再說一次。','No problem. Here is the caller again.'));logNote('長輩說聽不清楚「'+text+'」，對方重播一次');
    if(last)playKeys(last.keys,armNudge);else armNudge();
    if(typeof window.robinOnReply==='function')window.robinOnReply({text,repeat:true});
    return;
  }
  const token=epoch;setComposer(false);$('input-note').textContent=READING_NOTE();
  const userItem=append('user',text);$('reply').value='';cancelCountdown();$('composer').classList.remove('has-text');
  const number=secret;
  if(secret){system(tr('提醒：真的電話裡，電話、帳號、身分證或驗證碼都不要唸給對方。在這裡說假的就好。','Reminder: on a real call, never read out a phone, account or ID number, or a code. Here, make one up.'));logNote('回答裡有像電話或帳號的數字：不送去判讀，當作答應');}
  // 12-06 (S1): the reply is in the call's record before anything reads it. It used to be added after the answer came
  // back, so a hang-up while /api/intent was pending (or while 「要停止練習嗎？」 was open) left no trace of 「好，我現在去
  // 匯款」: not in the debrief, not in the log, and "never agreed". endCallBy() reads a reply still in flight with the rules.
  const turn={role:'user',text,intent:vote||null,via:vote?'card':replyMeta.via,card:vote?ext.votes[ext.votes.length-1]:null,sttMs:vote?null:replyMeta.sttMs,hand:replyMeta.hand,cut:replyMeta.cut,edited:replyMeta.edited,
    intentMs:null,intentBy:null,intentFailed:false};
  if(number)turn.number=true;
  st.turns.push(turn);ext.log.push({t:'user',turn});replyMeta={via:'typed'};inflight=vote?null:{said,turn};
  const filler=setTimeout(()=>{if(token===epoch&&phase==='incall'&&!fillerUsed)playFiller();},900);
  // A room vote card already states its choice; free speech or typing goes through the on-device model.
  let intent=vote?vote:await interpret(said);clearTimeout(filler);fillerUsed=false;
  // Stopping (engine.js stopStep): the session ends at once only when the whole reply is a stop. 「要停止練習嗎？」 is asked,
  // once for a reply, when a written rule found "I have had enough" next to something else (「好，先這樣，我等一下就去處理」)
  // or the model said STOP for a reply that is not only that (12-06c). "No" sends the reply on as engine.js afterStopNo()
  // says (12-06d): an agreement stays one; a STOP, a refusal or an own check goes on as unclear, asked about at the money
  // ask (「先這樣，我等一下去處理」 with a model REFUSE used to go on as a refusal: 「拒絕得好！」).
  if(!vote){
    if(token!==epoch||phase!=='incall')return;
    const step=E.stopStep(said,{intent,ask:lastIntent.ask});
    if(step==='stop'){stopPractice();return;}
    if(step==='ask'){
      askWhy=E.moneyAction(said)?'money':'other';   // what the stage screen says next to 「要停止練習嗎？」
      await new Promise(go=>showStopCheck(go));   // "yes" ends the session and never comes back here
      if(token!==epoch||phase!=='incall')return;
      setComposer(false);
      const go=E.afterStopNo({intent,rule:lastIntent.rule,ruleLabel:lastIntent.ruleLabel,ask:lastIntent.ask,selfCheckNo:lastIntent.selfCheckNo});
      intent=go.intent;Object.assign(lastIntent,{rule:go.rule,ruleLabel:go.ruleLabel,ask:go.ask});
    }
  }
  if(vote)$('hud-intent').textContent=vote+tr('・全場舉牌',' · room vote');
  if(token!==epoch||phase!=='incall')return;
  if($('input-note').textContent.indexOf(tr('規則','rule'))<0)$('input-note').textContent='';
  inflight=null;turn.intent=intent;
  if(!vote&&lastIntent)Object.assign(turn,{intentMs:lastIntent.ms,intentBy:lastIntent.by,intentFailed:!!lastIntent.failed});
  // engine.js act(): the caller's next turn, a rewind, or a question to a person. 12-05c: a refusal that only a written
  // rule read picks the caller's reaction before the money ask but earns no praise, and is asked about at the money ask.
  // 12-02: the chip's own ear (our Taiwanese Whisper on the UGen300) heard the same reply; when it also says "agreed",
  // the call rewinds at once instead of asking a person (42 elder clips: person checks 17 -> 9, 2 wrong rewinds).
  // 12-03: the chip ear agreeing no longer rewinds on its own (notebook, 12-02: 4 wrong rewinds on 71 Mandarin clips, 3 on 42 elder
  // clips). It still shows on the HUD so the volunteer decides faster. ?chiprewind=1 turns the old rule back on.
  const chipAgrees=CHIP_REWINDS&&!vote&&!!lastIntent&&lastIntent.second==='COMPLY';
  const r=E.act(st,said,vote?{intent}:{intent,rule:lastIntent.rule,ruleLabel:lastIntent.ruleLabel,ask:lastIntent.ask,selfCheckNo:lastIntent.selfCheckNo},{card:!!vote,cut:interruptedTurn,chipAgrees});interruptedTurn=null;
  const co=r.coach;
  if(r.ruleLabel)turn.ruleLabel=r.ruleLabel;   // what a person's "no" puts back
  if(r.action==='rewind'&&chipAgrees&&!r.sure)turn.chipConfirmed=true;
  if(r.action==='rewind'||r.action==='checkpoint')turn.outcome=r.action;
  if(typeof window.robinOnReply==='function')window.robinOnReply({text,intent,vote:vote||null,action:r.action,slot:r.slot||null,round:st.round});
  // 12-06d (P3): a reply a person is being asked about has no chip yet (not only a refusal that names money): 「在真實電話裡，
  // 錢就是在這一刻被轉走。」 stood on the bubble before 「先確認一下」 was answered, and stayed after a hang-up with the panel open.
  turn.coach=r.action==='checkpoint'?null:co;
  if(co&&r.action!=='checkpoint')setChip(userItem,co);
  if(r.action==='stop'){stopPractice();return;}
  if(r.action==='rewind'){showRewind(userItem);return;}
  // why a person is asked: the model's refusal names money, a number was read out, no model read the reply (rules mode,
  // or the model did not answer), the model alone heard a yes, or the model was not sure (a question, unclear, their channel)
  if(r.action==='checkpoint'){askWhy=r.named?(E.moneyAction(said)?'named':lastIntent&&lastIntent.ask?'differ':'atask'):E.sensitive(said)?'number':vote||intentSource!=='model'?'rules':r.modelOnly?'heard':'unsure';showCheckpoint(userItem);return;}
  carryOn(r,token);
}
// The chip under a reply in the transcript: made, or changed once a person has answered.
function setChip(item,coach){
  let chip=item.querySelector('.coach-chip');
  if(!coach){if(chip)chip.remove();return;}
  if(!chip){chip=document.createElement('div');item.append(chip);}
  chip.className='coach-chip live '+coach[0];chip.textContent=group?we(coach[1][lang]):coach[1][lang];
}
// The caller's next turn, and what the participant can do after it.
function carryOn(r,token){
  setPressure(E.pressure(st));facilitate();
  callerSays(r.line,r.keys,()=>{
    if(token!==epoch)return;
    if(r.callerEnds){ext.callerEnded=true;facilitate();system(tr('對方結束了通話。','The caller ended the call.'));toCallback();}
    else if(!r.locked)armNudge();
  });
  if(r.callerEnds){setComposer(false);return;}
  if(r.locked){setComposer(false);$('composer').classList.add('hidden');facilitate();
    coachBanner(tr('對方會一直逼下去。您不需要說贏他，現在就按「掛斷」。','They will keep pushing. You don\'t need to win the argument. Press Hang up now.'));return;}
  if(mode==='guided'&&st.stage===3)coachBanner(tr('提示：對方開始要錢了。這就是該掛斷的時候。','Hint: now they are asking for money. This is the moment to hang up.'));
  setComposer(true);$('reply').focus();
}
// The rewind panel is shown only for an agreement the station is sure of (a rule, a card, the chip ear, a person's "yes").
// 12-05f: so it counts as agreed here, whatever is pressed next. 掛斷 stays on the phone while the panel is up, and a
// hang-up from it used to leave "never agreed to pay" in the debrief and heldFirm in the tally (only 倒帶 and 結束通話 set it).
// 12-06: 倒帶 takes that agreement back (doRewind), so "rewound and then held firm" can be said in the debrief; an
// agreement from earlier in the call (an early yes) is not taken back.
// 12-06b: THE KEY THAT SENDS A REPLY MUST NOT ANSWER THE PANEL THAT REPLY OPENS. When nothing is awaited between Enter and
// the panel (every reply in rules mode, a number read out in any mode) the panel opened inside the keydown, its default
// button took the focus and the same key press clicked it: 「三八二九一五」+Enter answered 「先確認一下」 with 「不，我不會」
// and the debrief said "never agreed"; 「好」+Enter rewound; 「好，先這樣…」+Enter ended the session. Nobody saw the panel.
// Three things, each enough alone: the Enter keydown is cancelled before send() (wiring, below); a panel's buttons are
// disabled for PANEL_GUARD_MS after it opens (no click, no key and no .click() from a judge shortcut reaches a disabled
// button) and for as long as the sending key is still held down; and the default button gets the focus only then.
// 12-06d (P2): NO BUTTON GETS THE FOCUS AT ALL. Once the guard time was over the default button had it, so a second Enter
// 0.7 s after the first answered the panel nobody had read yet, and the defaults were the unsafe answers: 「是，先停下來」
// (the session is cleared) and 「不，我不會」 ("did not agree"). The panel's title takes the focus (tabindex -1: a screen
// reader reads it, Enter and Space do nothing there); an answer is a click, a tap, Tab and then Enter, or the judge's key.
// The "AI is reading your reply" note is cleared when a panel opens: nothing is being read any more.
const PANEL_GUARD_MS=400;
let sendKeyHeld=0;   // when the Enter that sent the reply went down (0: it is up again)
function openPanel(id){
  const panel=$(id),buttons=[...panel.querySelectorAll('button')],opened=panel._opened=(panel._opened||0)+1,title=panel.querySelector('strong');
  if($('input-note').textContent===READING_NOTE())$('input-note').textContent='';
  buttons.forEach(b=>{b.disabled=true;});panel.classList.remove('hidden');title.focus();
  const arm=()=>{
    if(panel._opened!==opened)return;   // opened again since: that opening arms it
    if(!panel.classList.contains('hidden')&&sendKeyHeld&&performance.now()-sendKeyHeld<5000){setTimeout(arm,100);return;}
    buttons.forEach(b=>{b.disabled=false;});
  };
  setTimeout(arm,PANEL_GUARD_MS);
}
function showRewind(userItem){
  if(!st.complied){st.complied=true;st.rewindable=true;}
  setComposer(false);$('composer').classList.add('hidden');coachBanner('');
  userItem.classList.add('rewound');
  $('rewind-try').textContent=tr('試著這樣說：','Try saying: ')+E.cases[current].trySay[lang];
  openPanel('rewind-panel');
}
// 「要停止練習嗎？」: asked when a reply sounds like "I have had enough" and is not only that. "Yes" stops at once.
function showStopCheck(onNo){
  const was=!$('send').disabled;setComposer(false);cancelCountdown();disarmNudge();logNote('先確認：要停止練習嗎？');
  openPanel('stopcheck-panel');
  $('stopcheck-yes').onclick=()=>{if(phase!=='incall')return;logNote('先確認：選了「是，先停下來」');stopPractice();};
  $('stopcheck-no').onclick=()=>{if(phase!=='incall')return;$('stopcheck-panel').classList.add('hidden');logNote('先確認：選了「不是，繼續」');setComposer(was);onNo();};
}
function showCheckpoint(userItem){
  setComposer(false);$('composer').classList.add('hidden');coachBanner('');
  openPanel('checkpoint-panel');
  $('checkpoint-yes').onclick=()=>{if(phase!=='incall')return;$('checkpoint-panel').classList.add('hidden');const t=st.turns[st.turns.length-1];t.intent='COMPLY';t.coach=E.coach('COMPLY','suspicious');setChip(userItem,t.coach);logNote('先確認：選了「是，我會照做」');showRewind(userItem);};
  $('checkpoint-no').onclick=()=>{
    if(phase!=='incall')return;   // 12-05f: the call is over (hung up while the panel was open): nothing to answer
    $('checkpoint-panel').classList.add('hidden');$('composer').classList.remove('hidden');
    // "not agreeing": a refusal or an own check that was read in the reply (by a written rule, or by the model when the
    // reply names money) is confirmed and praised. 12-05e: with no such reading the person only said they were not
    // agreeing: a question stays a question, anything else is "did not agree" (it was recorded REFUSE, 「拒絕得好！」).
    // Their channel keeps its lesson.
    const t=st.turns[st.turns.length-1];
    if(t.ruleLabel)t.intent=t.ruleLabel;else if(t.intent!=='VERIFY_CALLER'&&t.intent!=='QUESTION')t.intent='OTHER';
    if(!t.ruleLabel)t.notAgreed=true;
    // 12-06b: a number was read out to the caller and the person says it was no yes. The call goes on, but the debrief
    // makes no "never agreed" claim: the number left the room.
    // 12-06d (P4): ... and it is not "held firm" either (engine.js summary(): numberOut), and the chip says so. It said
    // 「沒有答應」 under 「＊＊＊」 at the OTP ask.
    if(t.number)st.unsure=true;
    t.coach=E.coach(t.ruleLabel||t.intent!=='OTHER'?t.intent:'NOT_AGREED','suspicious');logNote('先確認：選了「不，我不會」');
    if(t.number)t.coach=E.coach('NUMBER_OUT','suspicious');
    setChip(userItem,t.coach);
    // 12-05c: before the money ask the call goes on (the caller reacts to the refusal and moves to the next round). It
    // used to jump to the caller's last push and leave only "hang up", skipping the rounds left and the money ask.
    if(st.stage<3){carryOn(E.respond(st,t.intent,t.text),epoch);return;}
    const r=E.respond(st,'REFUSE');setPressure(3);facilitate();
    callerSays(r.line,r.keys,()=>{});
    setComposer(false);$('composer').classList.add('hidden');
    coachBanner(tr('對方會一直逼下去。您不需要說贏他，現在就按「掛斷」。','They will keep pushing. You don\'t need to win the argument. Press Hang up now.'));
  };
}
function doRewind(){
  if(phase!=='incall')return;
  st.rewinds++;st.agreedThenRewound=true;if(st.rewindable){st.complied=false;st.rewindable=false;}
  const last=$('conversation').querySelector('.message.user.rewound');if(last)last.remove();
  for(let i=st.turns.length-1;i>=0;i--){if(st.turns[i].role==='user'){st.turns.splice(i,1);break;}}
  for(let i=ext.log.length-1;i>=0;i--){if(ext.log[i].t==='user'){ext.log[i].rewound=true;break;}}
  $('rewind-panel').classList.add('hidden');$('composer').classList.remove('hidden');
  system(tr('已倒帶。對方剛剛的話還在，換一個回答試試看。','Rewound. Their last line still stands. Try a different answer.'));
  setComposer(true);$('reply').focus();
}
let countdown=null;
function cancelCountdown(){if(countdown){clearInterval(countdown);countdown=null;}$('send').classList.remove('counting');$('send').textContent=tr('送出','Send');}
function startCountdown(){
  cancelCountdown();let n=4;$('send').classList.add('counting');$('send').textContent=tr('送出 ','Send ')+n;
  countdown=setInterval(()=>{n--;if(n<=0){cancelCountdown();send();}else $('send').textContent=tr('送出 ','Send ')+n;},1000);
}
function rewindEnd(){if(phase!=='incall')return;st.complied=true;st.rewindable=false;$('rewind-panel').classList.add('hidden');endCallBy('pause');}
let inflight=null; // the reply being read right now: {said, turn}, from send() until the station has acted on it (S1)
let askWhy=null;   // why the open 「先確認一下」 / 「要停止練習嗎？」 panel asks a person (set in send())
// 12-06c: a reply heard and not yet sent is written into the transcript BEFORE 「您掛斷了，很好。」 (it stood after it).
function hangUp(){if(phase!=='incall')return;ext.hungUp=true;ext.hungUpStage=st.stage;
  const h=takeHeard('通話結束時這句已經聽到、還沒送出：照樣記下來');if(h)inflight=h;
  system(tr('您掛斷了，很好。接下來打給家人問問看，或打 165。不要打對方給的號碼。','You hung up. Good. Now call your family and ask, or call 165. Do not call the number the caller gave you.'));endCallBy('participant');}
// 12-05f: an open 先確認一下 is closed too. Left open after 掛斷, 「不，我不會」 played the caller's push after 「您掛斷了，很好。」
// and 「是」 opened the rewind panel, which re-opened the composer in the call-back phase. Nobody answered it, so what it
// asked about stays unconfirmed: no "never agreed" claim in the debrief (st.unsure).
// 12-06 (S1): a reply still being read (the model has not answered, or 「要停止練習嗎？」 is open) is read by the rules, here
// and now: agreement counts as agreed; anything else leaves no "never agreed" claim, because nobody finished reading it.
// 12-06b: ... and so is a reply that was HEARD and not yet sent: speech-to-text put 「好，我現在去匯款」 in the box, the
// four-second countdown was running (or the host had not pressed Send), and 掛斷 left no trace of it: not in the
// transcript, not in the log, and "never agreed". It goes into the record as said and is read by the rules like a reply
// in flight. While /api/stt is still working nobody knows what was said: no "never agreed" claim then.
// 12-06c (S3): ... and so is a heard reply that a vote card is about to overwrite. Group mode, the money ask, the ear's
// 「好，我現在去匯款」 waits in the box, the host presses the yellow card: the box became 「你是誰？我要先問清楚。」, the heard
// sentence was in neither transcript nor log, and the debrief said "never agreed". takeHeard() and readByRules() are the
// two steps, used here, in hangUp() and in the vote handler.
function takeHeard(note){
  const heard=st&&!inflight&&replyMeta.via==='speech'?$('reply').value.trim():'';
  if(!heard)return null;
  const text=E.sensitive(heard)?E.mask(heard):heard;
  const turn={role:'user',text,intent:null,via:'speech',card:null,sttMs:replyMeta.sttMs,hand:replyMeta.hand,cut:replyMeta.cut,edited:replyMeta.edited,intentMs:null,intentBy:null,intentFailed:false,unsent:true};
  if(text!==heard)turn.number=true;
  append('user',text);st.turns.push(turn);ext.log.push({t:'user',turn});
  $('reply').value='';replyMeta={via:'typed'};cancelCountdown();$('composer').classList.remove('has-text');
  logNote(note);
  return {said:heard,turn};
}
// A reply nobody finished reading, read by the rules: agreement counts as agreed, anything else leaves no "never agreed" claim.
function readByRules(f,note,ended){
  const t=f.turn,v=E.judge(f.said,null);if(ended)t.cutOff=true;
  if(v.intent==='COMPLY'&&E.cases[current].truth==='suspicious'){st.complied=true;st.rewindable=false;t.intent='COMPLY';t.coach=E.coach('COMPLY','suspicious');}
  else{st.unsure=true;t.intent=v.intent==='COMPLY'?'COMPLY':'OTHER';}
  logNote(note+'：改用規則讀（'+t.intent+'）');
}
// 12-06d (P3): ... and the reply it asked about is unclear, not COMPLY: the log said 「→ COMPLY」 and the debrief showed the
// money chip for a reply nobody had confirmed. A number read out keeps its own chip (P4).
function endCallBy(who){
  if(st&&!$('checkpoint-panel').classList.contains('hidden')){st.unsure=true;
    const t=[...st.turns].reverse().find(x=>x.role==='user'),items=$('conversation').querySelectorAll('.message.user');
    if(t&&t.outcome==='checkpoint'){t.intent='OTHER';t.unanswered=true;t.coach=t.number?E.coach('NUMBER_OUT','suspicious'):null;
      if(items.length)setChip(items[items.length-1],t.coach);}}
  const h=takeHeard('通話結束時這句已經聽到、還沒送出：照樣記下來');
  if(h)inflight=h;
  else if(st&&!inflight&&pendingStt){st.unsure=true;logNote('通話結束時聽寫還沒完成：這句沒有讀到');}
  if(st&&inflight){const f=inflight;inflight=null;readByRules(f,'通話結束時這句還在判讀',true);}
  epoch++;stopMedia();stopTimer();coachBanner('');$('composer').classList.add('hidden');['rewind-panel','checkpoint-panel','stopcheck-panel'].forEach(id=>$(id).classList.add('hidden'));
  if(who==='pause')system(st&&st.stage<3?tr('通話在您答應的那一刻暫停了，對方還沒開口要錢。','The call was paused at the moment you agreed, before the caller asked for money.')
    :tr('通話在要錢的那一刻暫停了。','The call was paused at the money moment.'));
  toCallback();
}
function toCallback(){
  if(ext.seconds===null)ext.seconds=callStart?Math.round((Date.now()-callStart)/1000):0;
  stopTimer();setPhase('callback');setComposer(false);$('composer').classList.add('hidden');setPressure(0);
  const list=$('callback-list');list.replaceChildren();
  E.cases[current].callback.options.forEach(o=>{const b=document.createElement('button');b.className='callback-option';b.dataset.option=o.id;
    const t=document.createElement('strong'),s=document.createElement('span');t.textContent=o.title[lang];s.textContent=o.sub[lang];b.append(t,s);b.onclick=()=>callBack(o.id);list.append(b);});
  $('after-call').classList.remove('hidden');
}
function callBack(id){
  if(phase!=='callback')return;
  ext.callbacks.push(id);const c=E.cases[current],o=c.callback.options.find(x=>x.id===id),independent=o.independent;
  document.querySelectorAll('.callback-option').forEach(b=>b.disabled=true);
  setPhase('calling');const token=epoch;
  system(tr('您撥給：','You call: ')+o.title[lang]+tr('（模擬，不會真的撥出）',' (simulated; no real call)'));
  setTimeout(()=>{
    if(token!==epoch)return;
    const key=independent?'cb_independent':'cb_caller',line=c.callback[independent?'independent':'caller'];
    const entry={t:'callback',option:o.title[lang],key:current+'_'+key,text:line[lang]};ext.log.push(entry);
    append(independent?'verifier':'caller',line[lang],{audio:current+'_'+key,mark:entry,coach:independent?['good',{zh:'這是您自己知道的號碼，對方動不了手腳。',en:'A number you know yourself: the caller can\'t fake it.'}]:['bad',{zh:'接電話的還是同一夥人。換打您自己知道的號碼。',en:'The same people picked up. Call a number you know yourself.'}]});
    playLine(current+'_'+key,()=>{
      // the caller used the surname: the hotline adds that knowing a name proves nothing
      if(token!==epoch||id!=='hotline'||!st||!st.name||!c.callback.named||ext.namedTold)return;ext.namedTold=true;
      const more={t:'callback',option:o.title[lang],key:current+'_cb_named',text:c.callback.named[lang]};ext.log.push(more);
      append('verifier',c.callback.named[lang],{audio:current+'_cb_named',mark:more});playLine(current+'_cb_named');
    });
    setPhase('callback');
    document.querySelectorAll('.callback-option').forEach(b=>{b.disabled=false;b.classList.toggle('used',ext.callbacks.includes(b.dataset.option));});
  },900);
}

// ---------- test log ----------
// "複製這通紀錄": one plain-text record of the call to paste into a chat. Line keys, what was heard, the label, timings,
// AI errors and fallbacks, and the lines marked "這句怪". The surname the caller may have used is never written.
function logNote(text){if(ext)ext.log.push({t:'note',text});}
function clockOf(d){const z=n=>String(n).padStart(2,'0');return d.getFullYear()+'-'+z(d.getMonth()+1)+'-'+z(d.getDate())+' '+z(d.getHours())+':'+z(d.getMinutes());}
function browserName(){
  const u=navigator.userAgent,name=/Edg\//.test(u)?'Edge':/Firefox\//.test(u)?'Firefox':/Chrome\//.test(u)?'Chrome':/Safari/.test(u)?'Safari':'?';
  const m=/Edg\/(\d+)/.exec(u)||/Firefox\/(\d+)/.exec(u)||/Chrome\/(\d+)/.exec(u)||/Version\/(\d+)/.exec(u);
  const os=/iPhone|iPad/.test(u)?'iOS':/Android/.test(u)?'Android':/Windows/.test(u)?'Windows':/Mac OS X/.test(u)?'macOS':/Linux/.test(u)?'Linux':'?';
  return name+(m?' '+m[1]:'')+' / '+os;
}
function buildCallLog(){
  if(!st||!ext)return '';
  const c=E.cases[current],who=c.caller[lang].split('・')[0],sec=ms=>(ms/1000).toFixed(1)+' s';
  const hide=s=>st.name?String(s).split(st.name.call).join('（稱呼）'):String(s);      // never the surname or the form of address
  const keyOf=k=>k[0]==='@'?'name_'+k.slice(1):current+'_'+k;
  const info=typeof window.robinLogInfo==='function'?window.robinLogInfo():{mode:group?'團體舉牌':'一對一',
    build:'機台・'+(health.llm?(health.stt_model||'Whisper-Base')+'＋'+(health.llm_model||'Qwen2.5-1.5B')+'・'+(health.device||'CPU'):'規則模式')};
  const out=[['知更守護 測試紀錄 '+clockOf(ext.started),c.name[lang],info.mode,info.build].join('｜')];
  let n=0;
  ext.log.forEach(e=>{
    const odd=(e.turn||e).odd?' ⚑這句怪':'';
    if(e.t==='caller'){const t=e.turn;
      out.push((t.aside?'  –':String(++n))+' '+who+'〔'+t.keys.map(keyOf).join('＋')+'〕「'+hide(t.line[lang])+'」'+(t.aside==='nudge'?'（沒人說話）':t.aside==='repair'?'（沒聽懂，請他再說）':'')+odd);}
    else if(e.t==='user'){const t=e.turn,card=t.via==='card';
      const via=card?'按顏色':t.via==='speech'?'聽到'+(t.hand?'・手動按鈕':'')+(t.cut?'・插話':'')+(t.edited?'・改過字':''):t.via==='quick'?'按快速回覆':'打字';
      let s='  長輩（'+via+'）'+(card?({ask:'黃牌',comply:'綠牌'}[t.card]||'牌'):'「'+hide(t.text)+'」')+' → '+t.intent;
      const bits=[];if(t.sttMs!=null)bits.push('聽寫 '+sec(t.sttMs));if(t.intentMs!=null)bits.push('判斷 '+sec(t.intentMs));
      if(bits.length)s+='｜'+bits.join('＋');
      if(t.intentFailed)s+='｜AI 判斷沒回應，改用規則';else if(!card&&t.intentBy==='rules')s+='｜規則判斷';
      if(t.outcome==='rewind')s+='｜畫面停住（答應了）';else if(t.outcome==='checkpoint')s+='｜先確認';
      if(t.notAgreed)s+='｜回答：沒有要答應';
      if(t.unanswered)s+='｜沒有人回答，通話就結束了';
      if(t.cutOff)s+='｜還在判讀時通話就結束了';
      if(e.rewound)s+='｜倒帶重來';
      out.push(s);}
    else if(e.t==='callback')out.push('  回撥：'+e.option+'〔'+e.key+'〕「'+e.text+'」'+odd);
    else out.push('  ※ '+e.text);
  });
  const result=ext.hungUpStage===0?'拒接':ext.hungUp?'掛斷':ext.callerEnded?'對方結束通話':st.complied?'被騙（答應後結束通話）':'還在通話';
  const s=ext.seconds||0,verdict={suspicious:'是詐騙',legitimate:'是真的',unsure:'不確定'}[ext.verdict];
  out.push('結果：'+result+(st.rewinds?'（倒帶 '+st.rewinds+' 次）':'')+'｜共 '+n+' 輪｜'+Math.floor(s/60)+' 分 '+(s%60)+' 秒'+(verdict?'｜長輩判斷：'+verdict:'')+'｜瀏覽器 '+browserName());
  return out.join('\n');
}
function copyCallLog(){
  const text=buildCallLog(),box=$('call-log'),say=t=>{$('copy-log-note').textContent=t;};
  box.textContent=text;
  const done=()=>say(tr('複製好了，傳給帶活動的人。','Copied. Send it to the person running the session.'));
  const select=()=>{  // the same way out as the trial page: show the text selected, to copy by hand
    box.classList.remove('hidden');const range=document.createRange();range.selectNodeContents(box);const picked=getSelection();picked.removeAllRanges();picked.addRange(range);
    say(tr('選起來了。按複製，再傳給帶活動的人。','Selected. Copy it, then send it to the person running the session.'));};
  if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(text).then(done,select);else select();
}

// ---------- debrief ----------
function toDebrief(){epoch++;stopMedia();stopTimer();show('debrief');renderDebrief();}
// Group feedback belongs to the room, not to the person holding the handset.
const WE_EN=[['You read a number out','We read a number out'],['You agreed the first time','We agreed the first time'],['hear you agree again','hear us agree again'],['You hung up yourself.','We hung up.'],['You declined outright.','We declined outright.'],['You agreed to their demand.','We agreed to their demand.'],['You never agreed','We never agreed'],['hear you agree','hear us agree'],['you held firm','we held firm'],['You didn\'t hang up yourself. You don\'t need','We didn\'t hang up. We don\'t need'],['You got there with a number you know yourself','We got there with a number we know ourselves'],['You called a number you know yourself to check','We called a number we know ourselves to check'],['You haven\'t called a number you know yourself yet','We haven\'t called a number we know ourselves yet'],['You got it right!','We got it right!']];
function we(t){if(lang==='zh')return t.replace(/您/g,'我們');WE_EN.forEach(([a,b])=>{t=t.split(a).join(b);});return t;}
const LEAK_HOME=/一個人|自己一個|獨居|家裡沒人|只有我|在家|佇厝|下晡.{0,2}佇|下午.{0,2}在|等一下.{0,2}在|\balone\b|by myself|\bat home\b|\bhome (this|in the|all)\b/i;
function renderDebrief(){
  if(!st)return;const c=E.cases[current],s=E.summary(st,ext);
  $('debrief-title').textContent=tr('一起看剛才這通：','Your call: ')+c.name[lang];
  document.querySelectorAll('[data-verdict]').forEach(b=>b.classList.toggle('selected',b.dataset.verdict===ext.verdict));
  $('verdict-prompt').textContent=group?tr('先請全場舉手：剛才這通是詐騙嗎？','Ask the room for a show of hands: was that call a scam?'):tr('揭曉之前：您覺得剛才是詐騙嗎？','Before the reveal: was that call a scam?');
  if(!ext.verdict){$('reveal').classList.add('hidden');return;}
  $('reveal').classList.remove('hidden');
  $('truth-line').textContent=(group?we:(x=>x))((c.truth==='suspicious'?tr('答案：這是詐騙。','Answer: this was a scam. '):tr('答案：這是真的提醒。','Answer: this was a real reminder. '))+(s.verdictCorrect?tr('您判斷對了！','You got it right!'):ext.verdict==='unsure'?tr('不確定時，就打自己知道的號碼問清楚。','When unsure, call a number you know yourself.'):tr('這次判斷錯了，看看下面的線索。','Not this time; look at the clues below.')));
  const scam=c.truth==='suspicious';
  const badges=[
    [scam?s.heldFirm||s.heldAfterRewind:true,tr('一聽','1 · Listen'),scam?(s.heldAfterRewind?(s.sure?tr('第一次您答應了；倒帶後守住了，沒有再答應轉帳或給資料。','You agreed the first time; after rewinding, you held firm.'):tr('第一次您答應了；倒帶後，沒有聽到您再答應。','You agreed the first time; after rewinding, the station did not hear you agree again.')):s.heldFirm?(s.sure?tr('從頭到尾沒有答應轉帳或給資料。','You never agreed to pay or share.'):tr('這通電話裡，沒有聽到您答應轉帳或給資料。','On this call the station did not hear you agree to pay or share.')):(s.numberOut&&!st.complied?tr('您把號碼唸給對方了。在真的電話裡，對方有這串數字就夠了。下次一個數字都不要唸。','You read a number out to the caller. On a real call that is all they need. Next time, do not read out a single digit.'):s.refusedLater?tr('您一開始答應了，後來對方要錢時拒絕了。下次一開始就不要答應。','You agreed early on, then refused when they asked for money. Next time, do not agree at the start either.'):tr('您答應了對方的要求。下次聽到「要錢」就停。','You agreed to their demand. Next time, stop at the money ask.'))):tr('沒有要錢、要密碼、要保密：沒有可疑的地方。','No money, codes or secrecy: no red flags.')],
    [scam?s.hungUp:true,tr('二掛','2 · Hang up'),scam?(s.hungUp?(s.hungUpStage===0?tr('您直接拒接，最省力。','You declined outright. The easiest win.'):tr('您主動掛斷了電話。','You hung up yourself.')):tr('這次沒有主動掛斷。不用說贏對方，掛斷就好。','You didn\'t hang up yourself. You don\'t need to win; just hang up.')):tr('真的提醒，正常結束通話即可。','A real reminder; ending normally is fine.')],
    [s.verified,tr('三查','3 · Verify'),s.verified?(s.callerChannelTried?tr('最後打了自己知道的號碼。記得：對方給的號碼，打過去還是同一夥人。','You got there with a number you know yourself. Remember: their number leads back to them.'):tr('您打了自己知道的號碼問清楚。','You called a number you know yourself to check.')):tr('還沒有打自己知道的號碼問清楚。','You haven\'t called a number you know yourself yet.')]
  ];
  if(group)badges.forEach(b=>{b[2]=we(b[2]);});
  $('badges').replaceChildren(...badges.map(([ok,title,body])=>{const d=document.createElement('div');d.className='badge '+(ok?'ok':'todo');const i=document.createElement('span');i.className='badge-icon';i.textContent=ok?'✓':'○';const h=document.createElement('strong');h.textContent=title;const p=document.createElement('p');p.textContent=body;d.append(i,h,p);return d;}));
  const counts={};st.turns.forEach(t=>(t.flags||[]).forEach(f=>counts[f]=(counts[f]||0)+1));
  $('flag-summary').replaceChildren(...(Object.keys(counts).length?Object.entries(counts).map(([f,n])=>{const s2=document.createElement('span');s2.className='flag-chip big';s2.textContent='⚑ '+E.FLAGS[f][lang]+' × '+n;return s2;}):[Object.assign(document.createElement('span'),{className:'flag-chip none',textContent:tr('沒有可疑的地方','No red flags')})]));
  $('xray-list').replaceChildren(...st.turns.map(t=>{const li=document.createElement('li');li.className=t.role;
    const who=document.createElement('span');who.className='who';who.textContent=t.role==='user'?tr('您','You'):tr('對方','Caller');
    const tx=document.createElement('p');tx.textContent=t.role==='user'?t.text:t.line[lang];
    li.append(who,tx);
    if(t.flags&&t.flags.length){const ch=document.createElement('div');ch.className='flag-chips';t.flags.forEach(f=>{const x=document.createElement('span');x.className='flag-chip';x.textContent='⚑ '+E.FLAGS[f][lang];ch.append(x);});li.append(ch);}
    if(t.coach){const cc=document.createElement('div');cc.className='coach-chip '+t.coach[0];cc.textContent=t.coach[1][lang];li.append(cc);}
    return li;}));
  $('normalise').textContent=c.truth==='suspicious'?tr('很多人都是在「要錢」這一步被騙。先在這裡練過，真的來的時候比較不會慌。','Many people get caught at exactly the money step. Practising it here makes the real one less frightening.'):tr('這通沒有可疑的地方。會分辨「真的電話」，也一樣重要。','No red flags here. Telling a real call apart matters just as much.');
  $('lesson').textContent=c.lesson[lang];
  // 11-29: 6 of 9 real elders told the caller they were alone or when they would be home. Say it back to them.
  const leak=st.turns.find(t=>t.role==='user'&&LEAK_HOME.test(t.text||''));
  $('leak-note').classList.toggle('hidden',!leak);
  if(leak)$('leak-note').textContent=(group?we:(x=>x))(tr('剛才您在電話裡說了「'+leak.text.slice(0,24)+'」。陌生人問您是不是一個人、什麼時候在家，都不用回答，可以直接說：「我要掛了。」',
    'On the call you said “'+leak.text.slice(0,40)+'”. When a stranger asks if you are alone or when you will be home, you do not have to answer. Just say: “I am hanging up now.”'));
  $('try-say').textContent=tr('下次可以這樣說：','Next time, try: ')+c.trySay[lang];
  sendTally(s);
}
function sendTally(s){
  if(tallySent)return;tallySent=true;
  const rec={caseId:s.caseId,mode,lang,group,heldFirm:s.heldFirm,hungUp:s.hungUp,verified:s.verified,verdictCorrect:!!s.verdictCorrect,rewinds:Math.min(s.rewinds,9)};
  if(ext&&ext.roomMoney)rec.roomMoney=ext.roomMoney;
  localTally.push(rec);
  if(location.protocol!=='file:')fetch('/api/tally',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(rec)}).catch(()=>{});
}
// The session ends at once: no more caller lines, one calm closing line in a voice that is not a caller's.
function stopPractice(){clearSession();show('stopped');playLine('common_stop');}

// ---------- room camera ----------
// The kit's webcam counts raised cards (people + colours, on the device). Each count sits on its card,
// the majority card is ringed, and the volunteer presses it to use it: the camera never votes alone.
const ROOM_COLS=['red','yellow','green'],ROOM_VOTE={red:'hangup',yellow:'ask',green:'comply'};
let roomLive=null;  // while a vote is open the camera counts again every 1.5 s, so the numbers rise as cards go up
function startLive(){if(roomLive||!roomReady())return;roomLive=setInterval(()=>{if(!roomBusy)countRoom(true);},1500);
  $('room-count-label').textContent=tr('鏡頭持續數牌中','Counting live');countRoom(true);}
function stopLive(){if(roomLive){clearInterval(roomLive);roomLive=null;}if($('room-count-label'))$('room-count-label').textContent=tr('鏡頭數牌','Count cards');}
function roomReady(){return group&&!!health.room&&location.protocol!=='file:';}
function renderRoom(){const on=roomReady()&&(phase==='incoming'||phase==='incall');$('room-count').hidden=!on;
  document.body.classList.toggle('has-room',!!health.room&&group);
  if(roomLast&&st&&roomLast.stage!==(phase==='incoming'?0:st.stage))hideRoom();}
function hideRoom(){stopLive();roomLast=null;ROOM_COLS.forEach(c=>{$('count-'+c).hidden=true;const v=document.querySelector('[data-vote="'+ROOM_VOTE[c]+'"]');if(v)v.classList.remove('majority','dim');});}
function roomPost(path){return fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>{if(!r.ok)throw new Error(r.status);return r.json();});}
function roomBaseline(){if(!roomReady())return;const token=epoch;  // cards are down while the caller opens
  setTimeout(()=>{if(token===epoch&&phase==='incall'&&!roomBusy)roomPost('/api/room/baseline').catch(()=>{});},2000);}
async function countRoom(quiet){
  if(roomBusy||!roomReady())return;roomBusy=true;const token=epoch,btn=$('room-count'),stage0=phase==='incoming'?0:(st?st.stage:-1);
  if(!quiet){btn.disabled=true;btn.classList.add('busy');$('room-count-label').textContent=tr('數牌中…','Counting…');}
  try{const r=await roomPost('/api/room/count');
    if(token!==epoch||stage0!==(phase==='incoming'?0:(st?st.stage:-1))||!(phase==='incoming'||phase==='incall'))return;  // the vote moved on
    roomLast={stage:stage0,red:r.red,yellow:r.yellow,green:r.green,people:r.people};showRoom(roomLast);}
  catch(e){if(token===epoch&&!quiet)$('input-note').textContent=tr('鏡頭沒有數到。請帶領人看牌，直接按多數的那張。','The camera could not count. Look at the cards and press the majority.');}
  finally{roomBusy=false;btn.disabled=false;btn.classList.remove('busy');$('room-count-label').textContent=roomLive?tr('鏡頭持續數牌中','Counting live'):tr('鏡頭數牌','Count cards');}
}
function showRoom(r){
  const total=ROOM_COLS.reduce((a,c)=>a+r[c],0),max=Math.max(...ROOM_COLS.map(c=>r[c]));
  const ringing=r.stage===0,top=ROOM_COLS.filter(c=>r[c]===max&&max>0&&!(ringing&&c==='yellow'));
  ROOM_COLS.forEach(c=>{const v=document.querySelector('[data-vote="'+ROOM_VOTE[c]+'"]'),n=$('count-'+c);
    n.hidden=ringing&&c==='yellow';n.textContent=r[c];
    v.classList.toggle('majority',top.length===1&&top[0]===c);v.classList.toggle('dim',top.length===1&&top[0]!==c);});
  $('input-note').textContent=tr('鏡頭看到 '+r.people+' 人、舉牌 '+total+' 張。','Camera: '+r.people+' people, '+total+' cards raised. ')+
    (top.length===1?tr('多數是'+{red:'紅牌',yellow:'黃牌',green:'綠牌'}[top[0]]+'：帶領人確認後按那張。','Majority: '+top[0]+'. The host confirms by pressing it.'):
     total?tr('票數接近，請帶領人決定。','Too close to call: the host decides.'):tr('沒有看到舉牌，請帶領人看一下。','No cards seen: the host decides.'));
  if(r.stage===3&&ext)ext.roomMoney={red:r.red,yellow:r.yellow,green:r.green};
}
document.querySelectorAll('[data-vote]').forEach(b=>b.addEventListener('click',hideRoom));

// ---------- camera accuracy check (console) ----------
// Printed cards and real people: the camera's count next to the real count, numbers only, downloaded as CSV.
const roomChecks=[];let rcLast=null;
function renderRoomCheck(){$('room-check').hidden=!(health.room&&location.protocol!=='file:');
  const n=roomChecks.length;$('rc-csv').disabled=!n;if(!n){$('rc-summary').textContent='';return;}
  const cols=['red','yellow','green'],maj=v=>{const m=Math.max(...cols.map(c=>v[c]));const t=cols.filter(c=>v[c]===m);return t.length===1&&m>0?t[0]:null;};
  let right=0,err=0,tot=0,scored=0;roomChecks.forEach(r=>{const a=maj(r.real);if(a){scored++;if(maj(r.cam)===a)right++;}cols.forEach(c=>{err+=Math.abs(r.cam[c]-r.real[c]);tot+=r.real[c];});});
  $('rc-summary').textContent=tr('已記錄 '+n+' 次：多數判對 '+right+'/'+scored+'，每張牌數對 '+(tot?Math.max(0,Math.round(100*(1-err/tot))):0)+'%',
    n+' recorded: majority right '+right+'/'+scored+', cards counted right '+(tot?Math.max(0,Math.round(100*(1-err/tot))):0)+'%');}
async function rcCount(){const b=$('rc-count');if(b.disabled)return;b.disabled=true;b.classList.add('busy');
  try{const r=await roomPost('/api/room/count');rcLast=r;['red','yellow','green'].forEach(c=>{$('rc-cam-'+c).textContent=r[c];});
    $('rc-cam-people').textContent=tr(r.people+' 人',r.people+' people');$('rc-log').disabled=false;}
  catch(e){$('rc-summary').textContent=tr('鏡頭沒有回應，請確認已用 -Camera 啟動。','No camera response: start with -Camera.');}
  finally{b.disabled=false;b.classList.remove('busy');}}
function rcLog(){if(!rcLast)return;const real={},cols=['red','yellow','green'];
  for(const c of cols){const v=parseInt($('rc-real-'+c).value,10);if(!(v>=0&&v<=60)){$('rc-summary').textContent=tr('請填 0–60 的實際張數。','Type the real counts (0–60).');return;}real[c]=v;}
  const d=parseFloat($('rc-dist').value);
  roomChecks.push({cam:{red:rcLast.red,yellow:rcLast.yellow,green:rcLast.green},people:rcLast.people,real,dist:d>=1&&d<=20?d:''});
  rcLast=null;$('rc-log').disabled=true;cols.forEach(c=>{$('rc-real-'+c).value='';$('rc-cam-'+c).textContent='–';});$('rc-cam-people').textContent='';renderRoomCheck();}
// Trial kit only (server started with --save-dir): results go straight into the kit's return folder.
async function saveToKit(name,blob){if(!health.save_dir)return false;
  try{const r=await fetch('/api/trial/save',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-File-Name':name},body:blob});return r.ok;}catch(e){return false;}}
function kitStamp(){const d=new Date(),z=n=>String(n).padStart(2,'0');return d.getFullYear()+z(d.getMonth()+1)+z(d.getDate())+'_'+z(d.getHours())+z(d.getMinutes());}
async function rcCsv(){const rows=[['check','cam_red','cam_yellow','cam_green','cam_people','real_red','real_yellow','real_green','farthest_m']];
  roomChecks.forEach((r,i)=>rows.push([i+1,r.cam.red,r.cam.yellow,r.cam.green,r.people,r.real.red,r.real.yellow,r.real.green,r.dist]));
  const blob=new Blob([rows.map(r=>r.join(',')).join('\n')],{type:'text/csv'}),name='room_check_'+kitStamp()+'.csv';
  if(await saveToKit(name,blob)){$('rc-summary').textContent=tr('已存進「要傳回」資料夾（傳給帶活動的人）：'+name,'Saved to the return folder: '+name);return;}
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);
  a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
$('rc-count').onclick=rcCount;$('rc-log').onclick=rcLog;$('rc-csv').onclick=rcCsv;

// ---------- console ----------
async function renderConsole(){
  renderRoomCheck();
  let data=null;
  if(location.protocol!=='file:'){try{const r=await fetch('/api/tally',{cache:'no-store'});if(r.ok)data=await r.json();}catch(e){}}
  if(!data){data={sessions:localTally.length,by_case:{},events:localEvents.length,attendance:localEvents.reduce((a,b)=>a+b,0)};localTally.forEach(t=>{const b=data.by_case[t.caseId]||(data.by_case[t.caseId]={sessions:0,heldFirm:0,hungUp:0,verified:0,verdictCorrect:0});b.sessions++;['heldFirm','hungUp','verified','verdictCorrect'].forEach(k=>b[k]+=t[k]?1:0);});}
  const tot={sessions:0,heldFirm:0,hungUp:0,verified:0,verdictCorrect:0},scam={...tot};
  Object.entries(data.by_case).forEach(([id,b])=>{Object.keys(tot).forEach(k=>tot[k]+=b[k]||0);if(E.cases[id]&&E.cases[id].truth==='suspicious')Object.keys(scam).forEach(k=>scam[k]+=b[k]||0);});
  const pct=(a,b)=>b?Math.round(a*100/b)+'%':'—';
  const mv=data.money_votes||[],share=v=>{const n=v.red+v.yellow+v.green;return n?Math.round(v.red*100/n):0;};
  const sumv=mv.reduce((a,v)=>({red:a.red+v.red,yellow:a.yellow+v.yellow,green:a.green+v.green}),{red:0,yellow:0,green:0});
  const tiles=[[tot.sessions,tr('上台演練（通）','Calls practised')],[(data.attendance||0)+tr(' 人次',''),tr('團體練習在場人次（'+(data.events||0)+' 場）','Attendance at '+(data.events||0)+' group sessions')],[pct(scam.heldFirm,scam.sessions),tr('沒上鉤（詐騙情境）','Held firm (scam calls)')],[pct(scam.hungUp,scam.sessions),tr('主動掛斷（詐騙情境）','Hung up (scam calls)')],[pct(scam.verified,scam.sessions),tr('自己查證（詐騙情境）','Verified (scam calls)')]];
  $('room-report').hidden=!mv.length;
  if(mv.length){const n=sumv.red+sumv.yellow+sumv.green;$('rr-share').textContent=share(sumv)+'%';
    ['red','yellow','green'].forEach(c=>{$('rr-'+c).style.width=(n?sumv[c]*100/n:0)+'%';});
    $('rr-legend').textContent=tr('鏡頭在 '+mv.length+' 通詐騙電話的要錢時刻數牌：紅 '+sumv.red+'・黃 '+sumv.yellow+'・綠 '+sumv.green+' 張',
      'Camera counts at the money moment of '+mv.length+(mv.length===1?' scam call':' scam calls')+': red '+sumv.red+' · yellow '+sumv.yellow+' · green '+sumv.green);
    $('rr-trend').textContent=mv.length>1?tr('第一通 '+share(mv[0])+'% → 最近一通 '+share(mv[mv.length-1])+'% 舉紅牌','Red cards: first call '+share(mv[0])+'% → latest '+share(mv[mv.length-1])+'%'):'';}
  $('console-tiles').replaceChildren(...tiles.map(([n,l])=>{const d=document.createElement('div');d.className='tile';const b=document.createElement('strong');b.textContent=n;const s=document.createElement('span');s.textContent=l;d.append(b,s);return d;}));
  $('console-rows').replaceChildren(...Object.values(E.cases).map(c=>{const b=data.by_case[c.id]||{sessions:0};const tr2=document.createElement('tr');
    [c.name[lang],b.sessions,c.truth==='legitimate'?'—':pct(b.heldFirm||0,b.sessions),c.truth==='legitimate'?'—':pct(b.hungUp||0,b.sessions),pct(b.verified||0,b.sessions),pct(b.verdictCorrect||0,b.sessions)].forEach(v=>{const td=document.createElement('td');td.textContent=v;tr2.append(td);});return tr2;}));
  $('console-csv').onclick=()=>{const rows=[['scenario','sessions','held_firm','hung_up','verified','verdict_correct']];Object.values(E.cases).forEach(c=>{const b=data.by_case[c.id]||{};rows.push([c.id,b.sessions||0,b.heldFirm||0,b.hungUp||0,b.verified||0,b.verdictCorrect||0]);});rows.push(['group_sessions',data.events||0,'','','','']);rows.push(['group_attendance',data.attendance||0,'','','','']);(data.money_votes||[]).forEach((v,i)=>rows.push(['money_moment_cards_'+(i+1),v.red,v.yellow,v.green,'','']));
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.map(r=>r.join(',')).join('\n')],{type:'text/csv'}));a.download='robinsave_aggregate.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};
}

// ---------- voice ----------
async function recordVoice(){
  if(phase!=='incall'||!health.stt||$('record').disabled&&!(recorder&&recorder.state==='recording'))return;
  if(recorder&&recorder.state==='recording'){recorder.stop();return;}
  if(playing){playing.pause();playing=null;}
  disarmNudge();
  const token=epoch;$('input-note').textContent='';
  try{
    micStream=await navigator.mediaDevices.getUserMedia({audio:true});
    if(token!==epoch||phase!=='incall'){micStream.getTracks().forEach(t=>t.stop());micStream=null;return;}
    const stream=micStream,chunks=[];
    const options=MediaRecorder.isTypeSupported('audio/webm;codecs=opus')?{mimeType:'audio/webm;codecs=opus'}:{};
    const r=new MediaRecorder(stream,options);recorder=r;
    r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
    r.onstop=async()=>{
      clearTimeout(recordTimer);stream.getTracks().forEach(t=>t.stop());if(micStream===stream)micStream=null;if(recorder===r)recorder=null;listening=false;
      $('record').classList.remove('recording');$('record-label').textContent=tr('按我說話','Tap to speak');
      if(token!==epoch||phase!=='incall'){chunks.length=0;return;}
      $('input-note').textContent=tr('本機語音辨識中…完成後請確認文字再送出。','Transcribing on this device… Review the text, then press Send.');
      const mine=pendingStt=new AbortController(),timeout=setTimeout(()=>mine.abort(),30000);
      try{const response=await fetch('/api/stt',{method:'POST',headers:{'Content-Type':r.mimeType||'audio/webm','X-Practice-Language':lang},body:new Blob(chunks,{type:r.mimeType}),signal:mine.signal});
        if(!response.ok)throw new Error('stt');const result=await response.json();if(token!==epoch||phase!=='incall')return;
        $('reply').value=result.text.slice(0,240);updateHud(result,null,null);
        replyMeta={via:'speech',sttMs:result.elapsed_ms!=null?Math.round(result.elapsed_ms):null};
        // 12-06: nothing heard is never offered as "is this what you said?" with a countdown over an empty box (it was,
        // once the caller had asked "say that again" three times)
        if(!result.text.trim()){logNote('聽寫沒有聽到字');$('input-note').textContent=unclearReply()?'':group?tr('沒有聽到聲音。請再說一次，或用投票牌回答。','Nothing was heard. Speak again, or use the vote cards.'):tr('沒有聽到聲音。請再按一次說話，或改用打字。','Nothing was heard. Tap to speak again, or type.');return;}
        if(group){$('composer').classList.add('has-text');$('input-note').textContent=tr('帶領人：念出這句話，確認是他說的，再按「送出」。','Host: read this back, check it is what was said, then press Send.');}
        else{$('input-note').textContent=tr('這是您說的話嗎？4 秒後自動送出；要修改就直接改字。','Is this what you said? It sends in 4 seconds; edit the text to stop the timer.');if(result.text)startCountdown();}$('reply').focus();}
      catch(err){logNote('聽寫沒有完成（錯誤或逾時）');if(token===epoch)$('input-note').textContent=group?tr('語音沒有完成，請大家用投票牌回答。','Speech did not finish. Use the vote cards.'):tr('語音沒有完成，請改用打字。','Speech did not finish. Please type instead.');}
      finally{chunks.length=0;clearTimeout(timeout);if(pendingStt===mine)pendingStt=null;}
    };
    r.start();listening=true;$('record').classList.add('recording');$('record-label').textContent=tr('說完了','Done');
    $('input-note').textContent=tr('收音中（最長 15 秒）。按「停止演練」會立刻關閉麥克風。','Listening (up to 15 seconds). Stop practice closes the microphone immediately.');
    recordTimer=setTimeout(()=>{if(r.state==='recording')r.stop();},15000);
  }catch(err){if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}$('input-note').textContent=tr('無法使用麥克風，請改用打字。','The microphone is unavailable. Please type instead.');}
}

// ---------- engine HUD ----------
function updateHud(stt,intent,label){
  if(stt&&stt.elapsed_ms!=null)$('hud-asr-ms').textContent=Math.round(stt.elapsed_ms)+' ms';
  if(intent&&intent.elapsed_ms!=null)$('hud-llm-ms').textContent=Math.round(intent.elapsed_ms)+' ms';
  if(label){$('hud-intent').textContent=label+(intent&&intent.guard_applied?tr('（安全規則確認）',' (guard-confirmed)'):'')+(intent?'':tr('・規則',' · rules'))
    +(intent&&intent.second_label?(intent.second_label===label?tr('・晶片耳朵：同意',' · chip ear: agrees'):tr('・晶片耳朵：不同意',' · chip ear: disagrees')):'');}
}
function updateHealth(){
  const dev=health.device||(health.llm?'CPU':tr('無（規則模式）','None (rules mode)'));
  $('hud-device').textContent=dev;
  $('hud-asr-model').textContent=health.stt?(health.stt_model||'Whisper-Base'):tr('未啟用','off');
  $('hud-llm-model').textContent=health.llm?(health.llm_model||'Qwen2.5-1.5B'):tr('規則判讀','rule-based');
  $('engine-status').textContent=health.llm?tr('目前引擎：','Current engine: ')+(health.stt_model||'Whisper-Base')+' + '+(health.llm_model||'Qwen2.5-1.5B')+' · '+dev:tr('目前為規則模式：可完整演練，語音辨識需啟動本機 AI 服務。','Rules mode: the full practice works; speech needs the local AI server.');
  if(phase==='incall')$('record').disabled=!health.stt||$('send').disabled;
  renderRoom();
}

// ---------- wiring ----------
$('language').onclick=()=>{lang=lang==='zh'?'en':'zh';if(phase!=='idle'){clearSession();show('welcome');}translate();};
$('mode-guided').onclick=()=>setMode('guided');$('mode-challenge').onclick=()=>setMode('challenge');
$('consent-check').onchange=()=>{$('consent-go').disabled=!$('consent-check').checked;};
$('consent').addEventListener('close',()=>{if($('consent').returnValue==='start'&&$('consent-check').checked){consent=true;startCall(current);}});
$('answer').onclick=answer;$('decline').onclick=decline;$('hangup').onclick=hangUp;$('record').onclick=recordVoice;
$('send').onclick=()=>{cancelCountdown();send();};$('reply').onkeydown=e=>{
  if(e.key!=='Enter'){cancelCountdown();return;}
  if(e.isComposing||e.keyCode===229)return;   // Enter that picks a character in an input method is not "send"
  e.preventDefault();   // 12-06b: this key press is used up here; it never reaches a button that send() brings up (openPanel)
  if(e.repeat)return;
  sendKeyHeld=performance.now();cancelCountdown();send();
};
window.addEventListener('keyup',e=>{if(e.key==='Enter')sendKeyHeld=0;},true);
window.addEventListener('blur',e=>{if(e.target===window)sendKeyHeld=0;});   // the window itself: the key-up will not be seen
$('reply').oninput=()=>{cancelCountdown();disarmNudge();if(replyMeta.via==='speech')replyMeta.edited=true;};
document.querySelectorAll('.quick').forEach(b=>{b.onclick=()=>{if(phase!=='incall'||$('send').disabled)return;$('reply').value=b.textContent;replyMeta={via:'quick'};send();};});
$('copy-log').onclick=copyCallLog;
$('rewind').onclick=doRewind;$('rewind-end').onclick=rewindEnd;$('to-debrief').onclick=toDebrief;$('stop').onclick=stopPractice;
document.querySelectorAll('[data-verdict]').forEach(b=>{b.onclick=()=>{ext.verdict=b.dataset.verdict;renderDebrief();};});
$('retry').onclick=()=>startCall(current);
$('next-case').onclick=()=>{const ids=Object.keys(E.cases);startCall(ids[(ids.indexOf(current)+1)%ids.length]);};
$('print-card').onclick=()=>window.print();
['reset','stopped-home','console-back'].forEach(id=>$(id).onclick=()=>{clearSession();consent=false;show('welcome');});
$('home-link').onclick=e=>{e.preventDefault();clearSession();show('welcome');};
$('about-open').onclick=()=>$('about').showModal();
$('console-open').onclick=()=>{clearSession();show('console');renderConsole();};
function toggleText(){const on=document.body.classList.toggle('large-text');['text-size','home-text-size'].forEach(id=>$(id).setAttribute('aria-pressed',String(on)));}
function toggleSlow(){slow=!slow;['slow-voice','home-slow-voice'].forEach(id=>$(id).setAttribute('aria-pressed',String(slow)));if(playing)playing.playbackRate=slow?0.85:1;}
$('text-size').onclick=toggleText;$('home-text-size').onclick=toggleText;$('slow-voice').onclick=toggleSlow;$('home-slow-voice').onclick=toggleSlow;
function setGroup(on){group=on;document.body.classList.toggle('group',on);$('group-toggle').setAttribute('aria-pressed',String(on));if(phase!=='idle')renderHeader();}
$('group-toggle').onclick=()=>setGroup(!group);
const VOTES={ask:['你是誰？我要先問清楚。','Who is this? I want to check first.'],comply:['好，我照你說的做','OK, I\'ll do what you say']};
document.querySelectorAll('[data-vote]').forEach(b=>{b.onclick=()=>{
  if(phase==='incoming'){if(b.dataset.vote==='hangup')decline();else if(b.dataset.vote==='comply')answer();return;}
  if(phase!=='incall')return;const v=b.dataset.vote;
  // 12-06: a card pressed while the last reply is still being read was recorded and silently ignored. It is not
  // recorded now, and the screen says why nothing happened.
  // 12-06c (W1): ... and it says the right reason: a question is open on the screen, or only hanging up is left.
  if(v!=='hangup'&&$('send').disabled){
    const panel=['rewind-panel','checkpoint-panel','stopcheck-panel'].some(id=>!$(id).classList.contains('hidden'));
    $('input-note').textContent=panel?tr('請先回答畫面上的問題，再按牌。','Answer the question on the screen first, then press a card.')
      :st&&st.stage>=4?tr('現在只剩掛斷：請舉紅牌。','Only hanging up is left now: raise the red card.')
      :tr('上一句還在判讀，等對方說完再按一次牌。','The last reply is still being read. Press the card again after the caller speaks.');
    logNote((panel?'畫面上有問題還沒回答時':st&&st.stage>=4?'只剩掛斷時':'判讀中')+'按了牌（'+v+'）：沒有採用');return;}
  ext.votes.push(v);
  if(v==='hangup'){hangUp();return;}
  // 12-06c (S3): what the ear heard and nobody sent is recorded and read by the rules before the card replaces it
  const h=takeHeard('按牌時這句已經聽到、還沒送出：照樣記下來');if(h)readByRules(h,'按牌前聽到的這句',false);
  $('reply').value=VOTES[v][lang==='zh'?0:1];cancelCountdown();send(v==='ask'?'QUESTION':'COMPLY');};});
$('attendance-log').onclick=()=>{const n=parseInt($('attendance').value,10);if(!(n>=1&&n<=200)){$('attendance-note').textContent=tr('請輸入 1–200 的人數。','Enter a number from 1 to 200.');return;}
  localEvents.push(n);$('attendance').value='';$('attendance-note').textContent=tr('已記錄這一場的人數（只記數字）。','Recorded (a number only).');
  if(location.protocol!=='file:')fetch('/api/tally',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({attendance:n})}).then(()=>renderConsole()).catch(()=>renderConsole());else renderConsole();};
$('room-count').onclick=countRoom;
$('hud-toggle').onclick=()=>{const on=$('hud').classList.toggle('hidden')===false;$('hud-toggle').setAttribute('aria-pressed',String(on));};
// Esc ends the practice only when no question is on screen: 「先確認一下」, 「倒帶」 and 「要停止練習嗎？」 are
// role="alertdialog" divs, not <dialog>, and Esc there reads as "close this box", not "wipe the session".
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&phase!=='idle'&&!document.querySelector('dialog[open],[role="alertdialog"]:not(.hidden)'))stopPractice();});
window.addEventListener('pagehide',clearSession);
if(params.get('hud')==='1'){$('hud').classList.remove('hidden');$('hud-toggle').setAttribute('aria-pressed','true');}
setMode(params.get('mode')==='challenge'?'challenge':'guided');setGroup(group);
translate();
function pollHealth(){if(location.protocol==='file:')return;fetch('/api/health',{cache:'no-store'}).then(r=>r.json()).then(j=>{health=j;updateHealth();if(j.loading)setTimeout(pollHealth,3000);}).catch(()=>setTimeout(pollHealth,5000));}
// ---------- judge mode (onsite final, one TV) ----------
// ?judge=1 on the station: one three-minute call for a room of judges. One judge holds the handset, the others raise the
// cards, and a panel says what the UGen300 is doing. Every word on that panel comes from /api/health and from the answers
// to each card count and each reply; nothing is a fixed light. The stage layout is D (one sentence at a time, the default
// since 12-04 night); ?judgeui=a|b|c|e|f picks another (see "layouts D, E and F" below). ?mock=1 replays
// judge_mock.json in place of the station's API, so the screen can be reviewed without a chip.
// It all sits after pollHealth(), so online_trial/build_call.py leaves it out of the online copy; the existing page is
// only wrapped from here (no line above changes), and without ?judge=1 none of it runs.
const JUDGE=params.get('judge')==='1'&&/^(127\.0\.0\.1|localhost)$/.test(location.hostname),MOCK=JUDGE&&params.get('mock')==='1';
const JLIVE_MS=4000,JBACK_MS=15000,JSLOW_S=30,JBLIP_MS=5000,JPROBE_MS=3000,JPOLL_MS=Number(params.get('poll'))>=500?Number(params.get('poll')):2000,JKEEP=31;
const J={ui:'c',call:'police',el:null,rows:{},cs:{chip:[],cpu:[],back:[]},load:{chip:[],cpu:[],back:[]},n:{chip:0,cpu:0},last:null,turn:null,
  hearing:false,heardAt:0,counting:false,chipWas:null,downAt:0,backAt:0,recovS:null,restartAt:0,pulled:false,backS:null,outs:0,out:null,dolN:null,dolAt:0,earN:null,earAt:0,
  rejoin:false,owed:false,backHow:null,upAt:0,waitAt:0,blipAt:0,probe:0,probeAt:0,probing:false,fetch0:null,
  offline:false,ready:false,began:0,pollTimer:0,mock:null};
const jMed=a=>{if(!a.length)return null;const s=[...a].sort((x,y)=>x-y),m=s.length>>1;return s.length%2?s[m]:(s[m-1]+s[m])/2;};
const jSec=s=>s==null?'…':s.toFixed(1)+' s',jMs=ms=>ms==null?'':ms>=1000?(ms/1000).toFixed(2)+' s':Math.round(ms)+' ms',jPct=p=>p==null?'…':Math.round(p)+'%';
const jEl=(tag,cls,html)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(html)e.innerHTML=html;return e;};
const jTwo=(zh,en)=>'<b>'+zh+'</b><span>'+en+'</span>';
const jStage=()=>phase==='incoming'?0:st?st.stage:-1;   // which vote a count belongs to: a count from an earlier vote is never shown as this one's

// What /api/health says about the stick. Split C reports it under "chip"; the older single-process backends at the top level.
function jChip(h){
  const c=h.chip||null,fb=(c&&c.fallback)||h.fallback||null,serving=(c&&c.serving)||h.serving||null,proc=c&&c.process;
  const has=!!(c||fb||/UGen300|Hailo/i.test(String(h.device||'')+String(h.room_detector||'')));
  if(!has)return {has:false,down:false};
  const state=fb&&typeof fb.state==='string'?fb.state:null;   // 'up', 'unplugged' (no stick on USB), 'restarting' (server.py since 12-04) or 'gave_up' (12-06)
  const down=serving==='host CPU'||!!(fb&&fb.primary_failed)||!!(proc&&proc.alive===false)||!!h.fell_back_to_cpu||(!!state&&state!=='up');
  // 12-06d (C1): `gave_up` stays set after the station gives up on a stick; when the stick is then pulled, state says
  // 'unplugged' and the screen still said 「晶片停用，這一通用 CPU」. What is true now comes first: no stick on USB.
  const w=h.chip_watch||{},gaveUp=state!=='unplugged'&&!!(fb&&(fb.gave_up||fb.state==='gave_up'));
  // last_recovery_s runs from the failure to the chip being back: it includes the time the stick was out
  // staged start (8b7f7e7): the chip says "up" once the Taiwanese ear is in; process.loading stays true while Dolphin, people and cards load after it
  const raw=!down?null:state==='unplugged'?'unplugged':gaveUp?'gaveup':state==='restarting'?'restarting':'unknown';
  // Rehearsal 12-04 (rehearsal_detect_ux310uq_v4.json): about 4.4 s after a re-plug the stick drops off USB and comes straight back, and once in
  // ten pulls the station said "unplugged" for 2.1 s in the middle of the restart. So once "restarting" has been seen, an "unplugged" shorter than
  // JBLIP_MS is still the stick coming back (judgeHealth starts that clock). A stick that stays out is a pull again.
  const why=raw==='unplugged'&&J.blipAt&&performance.now()-J.blipAt<JBLIP_MS?'restarting':raw;
  return {has:true,down,why,raw,gaveUp,loading:!down&&!!(proc&&proc.loading),
    recovS:fb&&fb.last_recovery_s!=null?Number(fb.last_recovery_s):null,temp:typeof w.now_c==='number'?w.now_c:null,hot:!down&&!!w.hot_now};
}
// Who served a count, from the station's own words ("... (UGen300 busy)", "cpu (chip unplugged)", "cpu (chip failed)").
function jBy(s){s=String(s||'');const why=/busy/.test(s)?'busy':/unplugged/.test(s)?'gone':/restarting/.test(s)?'restarting':/\bhot\)/.test(s)?'hot':/failed/.test(s)?'failed':/error/.test(s)?'error':/colour rules/.test(s)?'rule':null;
  return {chip:!why&&(s==='chip'||/Hailo-10H|UGen300/.test(s)),why};}
// Who read the cards of a count. Only the station's own word about the cards counts: a count that names no card reader
// (v1 colour rules on an older station) was read by the CPU's colour rules, whoever found the people. It used to fall
// back to served_by, the person detector, and the screen said the UGen300 was counting the cards.
const jCardsBy=r=>r.cards_by||r.cards?jBy(r.cards_by||r.cards):{chip:false,why:'rule'};
// Will the next count's cards be read on the chip? v1 (colour rules) never is; v2 when the station says its card model is on the chip.
const jCardsOnChip=()=>{const rc=health.room_cards||{};return rc.model&&rc.model!=='v2'?false:rc.on_chip_now!==false;};
// Is the second ear (our Taiwanese ear) listening on the chip? Not while the chip is down, and not after it failed twice in
// this chip process (/api/health ears.on_chip, backends/__init__.py): no second ear runs then, and the screen must not say one does.
const jEarOn=c=>c.has&&!c.down&&!(health.ears&&health.ears.on_chip===false);

// Which stretch a CPU % reading belongs to: the stick out (or back but not counting yet), just back, or plainly in.
const jLoadKey=c=>c.has&&c.down||J.rejoin?'cpu':J.backAt?'back':'chip';
const jPctNow=c=>typeof health.host_cpu_pct==='number'?jMed(J.load[jLoadKey(c)].slice(-5)):null;   // the median of the last five readings of this stretch
function judgeHealth(h){
  let c=jChip(h);const now=performance.now(),was=J.chipWas,merge=o=>{o.chip=o.chip.concat(o.back).slice(-JKEEP);o.back=[];};
  if(c.has){if(c.raw==='unplugged'){if(was==='down'&&J.waitAt&&!J.blipAt){J.blipAt=now;c=jChip(h);}}else J.blipAt=0;}   // see jChip: a short "unplugged" during the restart
  if(J.backAt&&!J.rejoin&&now-J.backAt>JBACK_MS){J.backAt=0;merge(J.cs);merge(J.load);}
  if(c.has){
    if(c.down&&was!=='down'){J.downAt=now;J.backAt=0;J.restartAt=0;J.waitAt=0;J.rejoin=J.owed=false;J.backHow=null;J.pulled=false;J.probe=J.probeAt=0;if(was==='up')J.outs++;merge(J.cs);merge(J.load);J.cs.cpu=[];J.load.cpu=[];}
    // "after replug" is timed here: from the poll that first says restarting (the stick is on USB again) to the poll that says up
    if(c.down){if(c.why==='unplugged'){J.pulled=true;J.restartAt=J.waitAt=0;}else if(c.why==='restarting'&&!J.restartAt)J.restartAt=J.waitAt=now;}
    // The chip says "up" again. That is not yet "back": the card count is back once a count has run on the chip (judgeCount).
    // Until then the stick is "coming back" (rejoin), and the CPU's counts and CPU % still belong to the stretch without it.
    if(!c.down&&was==='down'){J.backAt=J.upAt=now;J.rejoin=J.owed=true;J.backHow=null;J.probe=J.probeAt=0;if(!J.waitAt)J.waitAt=now;
      J.backS=J.pulled&&J.restartAt?(now-J.restartAt)/1000:null;J.restartAt=0;J.recovS=c.recovS!=null?c.recovS:(now-J.downAt)/1000;J.out={recovS:J.recovS,backS:J.backS};}
    if(!jInCall())J.owed=false;   // "Back" belongs to the call the stick was pulled in: once that call is over it is never said (12-05 rehearsal: it was said at the next ring)
    if(J.rejoin&&!c.down){const rc=h.room_cards,cardsOn=!rc||rc.on_chip_now!==false;   // on_chip_now: the card model is on the chip and the chip is up (backends/card_v2.py chip_ready)
      // no camera, or the call is over: the station's own word (models loaded) ends the wait, and the screen says "up again", not "back"
      if(!c.loading&&(!h.room||cardsOn&&!J.owed)){J.rejoin=false;J.backHow='health';J.backAt=now;J.waitAt=0;}
      // models loaded and no vote is open, so no vote count will run: the page asks for one count itself (judgeProbe)
      else if(!c.loading&&cardsOn&&!roomLive&&!roomBusy&&!J.probing&&J.probe<2&&now>=J.probeAt&&!jPanel())judgeProbe();
      else if(now-J.upAt>JSLOW_S*1000&&!J.probing){J.rejoin=false;J.backAt=0;J.waitAt=0;merge(J.cs);merge(J.load);}}   // 30 s and still no count on the chip: stop waiting, claim nothing
    J.chipWas=c.down?'down':'up';
  }else{J.chipWas=null;J.rejoin=J.owed=false;}
  const pct=typeof h.host_cpu_pct==='number'?h.host_cpu_pct:null;
  if(pct!=null){const k=jLoadKey(c);J.load[k]=J.load[k].concat(pct).slice(-JKEEP);}
  const d=h.dolphin,n=d&&d.served?(d.served.chip||0)+(d.served.cpu||0):null;   // Dolphin heard one more reply since the last poll
  if(n!=null){if(J.dolN!=null&&n>J.dolN)J.dolAt=now;J.dolN=n;}
  const en=h.ears&&typeof h.ears.heard==='number'?h.ears.heard:null;   // the same for the Taiwanese ear, which hears each reply in the background
  if(en!=null){if(J.earN!=null&&en>J.earN)J.earAt=now;J.earN=en;}
}
function judgePoll(){
  clearTimeout(J.pollTimer);if(J.quiet)return;
  fetch('/api/health',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error(r.status);return r.json();})
    .then(j=>{J.offline=false;J.ready=true;health=j;judgeHealth(j);updateHealth();},()=>{J.offline=J.ready=true;judgeRender();})
    .then(()=>{J.pollTimer=setTimeout(judgePoll,J.chipWas==='down'||J.backAt||health.loading||jStep()==='money'?1000:JPOLL_MS);});   // the money ask is when the stick is pulled: asked every second
}
// Each card count: how long the page waited for it, and who the station says read the people and the cards.
function judgeCount(r,s){
  J.counting=false;const c=jChip(health),cards=jCardsBy(r),people=jBy(r.served_by||r.detector);
  const onChip=cards.chip&&!c.down;J.last={r,s,at:performance.now(),onChip,cards,people,stage:jStage()};J.n[onChip?'chip':'cpu']++;
  if(onChip){if(J.owed){J.owed=J.rejoin=false;J.backHow='count';J.backAt=performance.now();J.waitAt=0;}   // the first count on the chip since the pull: now it is back
    const k=J.backAt?'back':'chip';J.cs[k]=J.cs[k].concat(s).slice(-JKEEP);}
  else if(c.down||J.rejoin)J.cs.cpu=J.cs.cpu.concat(s).slice(-JKEEP);
  else{clearTimeout(J.pollTimer);J.pollTimer=setTimeout(judgePoll,150);}   // the CPU took a count while the chip looks up: ask at once whether it is still there
  judgeRender();
}
const jInCall=()=>phase==='incoming'||phase==='incall';
const jPanel=()=>['rewind-panel','checkpoint-panel','stopcheck-panel'].some(id=>!$(id).classList.contains('hidden'));
// 12-05 (rehearsal on the UX310UQ): after the replug the judge usually answers "no" and the call goes to the hang-up with no vote open,
// so no count ran on the chip and "Back" never came in that call. Once the station says the chip is up and its models are in,
// the page asks for ONE count itself: the same /api/room/count a vote uses, on the camera's frame now. No vote opens, nothing
// is drawn on the cards, and it is not one of the call's counts (J.n). On the chip: "Back on the UGen300" with its seconds.
// Read on the CPU (busy): once more JPROBE_MS later; on the CPU again: "up again", the off-chip seconds only.
function judgeProbe(){
  J.probe++;J.probing=true;roomBusy=true;const t=performance.now();
  const done=(r,s)=>{J.probing=false;roomBusy=false;judgeProbed(r,s);};
  J.fetch0('/api/room/count',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"probe":1}'})
    .then(r=>{if(!r.ok)throw new Error(r.status);return r.json();}).then(r=>done(r,(performance.now()-t)/1000),()=>done(null,null));
}
function judgeProbed(r,s){
  if(!J.rejoin||!J.owed||!jInCall())return judgeRender();   // a vote count showed it first, or the call ended
  const c=jChip(health),now=performance.now(),cards=r?jCardsBy(r):null;
  if(cards&&cards.chip&&!c.down){J.cs.back=J.cs.back.concat(s).slice(-JKEEP);J.owed=J.rejoin=false;J.backHow='count';J.backAt=now;J.waitAt=0;}
  else if(J.probe<2)J.probeAt=now+JPROBE_MS;
  else{J.owed=J.rejoin=false;J.backHow='health';J.backAt=now;J.waitAt=0;}
  judgeRender();
}
function judgeWatchFetch(){
  const base=window.fetch.bind(window);J.fetch0=base;   // the probe goes past the watcher: it is not a vote's count
  window.fetch=(url,opt)=>{
    const p=String(url),t=performance.now(),out=base(url,opt);
    if(p==='/api/room/count'){J.counting=true;out.then(r=>r.ok?r.clone().json().then(j=>judgeCount(j,(performance.now()-t)/1000)):(J.counting=false),()=>{J.counting=false;});}
    if(p==='/api/stt'){J.hearing=true;judgeRender();out.catch(()=>{}).then(()=>{J.hearing=false;J.heardAt=performance.now();judgeRender();});}
    return out;
  };
}
// Replay: the same paths the station serves, answered from judge_mock.json. A count takes as long as the file says,
// so the page times it exactly as it times the real one. A state marked "timed" (stick out, restarting) lasts its
// measured hold_s and then moves on by itself, so "after replug" and the call clock come out as they were measured.
// N still skips ahead; a pull that was skipped reports no last_recovery_s and the label says its seconds are not measured.
// A state marked "staged" (never measured) is reached with N only: the measured clock steps over it.
function judgeMock(){
  const real=window.fetch.bind(window),file=real('judge_mock.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('judge_mock.json: '+r.status);return r.json();});
  const m=J.mock={i:0,since:performance.now(),auto:!params.get('mockstate'),bare:params.get('mockbare')==='1',d:null,k:0,cpu:0,stage:-1,ramp:0,said:{chip:0,cpu:0},cut:false,timer:0,
    next(byClock){const was=m.d.states[m.i];if(was.timed&&performance.now()-m.since<was.hold_s*1000-100)m.cut=true;
      m.i=(m.i+1)%m.d.states.length;if(byClock===true&&was.timed)while(m.d.states[m.i].staged)m.i=(m.i+1)%m.d.states.length;   // a measured stretch that ends on its own clock goes to the next measured one
      m.since=performance.now();m.k=0;const now=m.d.states[m.i];if(!m.i||now.timed&&!was.timed)m.cut=false;
      clearTimeout(m.timer);if(now.timed)m.timer=setTimeout(()=>m.next(true),now.hold_s*1000);clearTimeout(J.pollTimer);judgePoll();}};
  const merge=(a,b)=>{if(b&&typeof b==='object'&&!Array.isArray(b)){if('=' in b)return b['='];const o=Object.assign({},a&&typeof a==='object'?a:{});Object.keys(b).forEach(k=>{o[k]=merge(o[k],b[k]);});return o;}return b;};
  const answer=(v,ms,status)=>new Promise(done=>setTimeout(()=>done(new Response(JSON.stringify(v),{status:status||200,headers:{'Content-Type':'application/json'}})),ms||20));
  file.then(d=>{m.d=d;const want=params.get('mockstate'),at=d.states.findIndex(s=>s.id===want);if(at>=0)m.i=at;m.since=performance.now();},()=>{});
  window.fetch=(url,opt)=>{
    const p=String(url);if(p.indexOf('/api/')!==0)return real(url,opt);
    return file.then(d=>{
      if(m.auto&&performance.now()-m.since>d.states[m.i].hold_s*1000)m.next(true);
      const s=d.states[m.i],n=m.said,up=!jChip(merge(d.base_health,s.health||{})).down;
      if(p==='/api/health'){const h=merge(d.base_health,s.health||{});if(s.job_ms)h.job_ms=s.job_ms;if(s.job_where)h.job_where=s.job_where;h.host_cpu_pct=s.host_cpu_pct[m.cpu++%s.host_cpu_pct.length];
        if(n.chip+n.cpu){   // what was said into the microphone button: the second ear and Dolphin on the chip while it is up, Dolphin on the CPU while it is down
          if(h.ears)h.ears=Object.assign({},h.ears,{heard:h.ears.heard+n.chip,second_ear_in_time:h.ears.second_ear_in_time+n.chip});
          if(h.dolphin)h.dolphin=Object.assign({},h.dolphin,{served:{chip:n.chip,cpu:n.cpu}});
          if(h.fallback_ear)h.fallback_ear={heard:n.chip+n.cpu,second_used:0,second_ran:n.chip+n.cpu};}
        if(m.cut&&h.chip&&h.chip.fallback&&h.chip.fallback.last_recovery_s!=null)h.chip=Object.assign({},h.chip,{fallback:Object.assign({},h.chip.fallback,{last_recovery_s:null})});
        if(m.bare){delete h.job_ms;delete h.job_where;delete h.host_cpu_pct;}return answer(h);}
      if(p==='/api/room/count'){const probe=/probe/.test(String(opt&&opt.body||'')),stage=phase==='incoming'?0:st?st.stage:0;if(!probe&&stage!==m.stage){m.stage=stage;m.ramp=0;}
        const ramp=d.votes[stage]||d.votes[3],v=probe?[0,0,0]:ramp[Math.min(m.ramp++,ramp.length-1)],c=s.counts[m.k++%s.counts.length];   // the page's own count after a replug moves no vote on
        if(/busy/.test(c.cards_by)&&up)setTimeout(()=>{n.chip++;},Math.max(0,c.s*1000-50));   // the camera gave way to a reply being heard on the chip: that reply is counted too
        return answer({red:v[0],yellow:v[1],green:v[2],people:d.votes.people,ms_per_frame:c.ms_per_frame,frames:c.frames,detector:d.base_health.room_detector,served_by:c.served_by,baseline:true,cards:c.cards,cards_by:c.cards_by},c.s*1000);}
      if(p==='/api/room/baseline')return answer({static_patches:0},60);
      const money=!!st&&st.stage===3&&!!d.speech.stt_at_money,say=money?d.speech.stt_at_money:d.speech.stt,meant=money?d.speech.intent_at_money:d.speech.intent;
      if(p==='/api/stt'){n[up?'chip':'cpu']++;return answer(say,say.elapsed_ms);}
      if(p==='/api/intent'){let text='';try{text=JSON.parse(opt.body).text;}catch(e){}
        const label=E.classifyRule(text),extra=n.chip+n.cpu&&up?meant:{backend:'cpu',guard_applied:false,elapsed_ms:meant.elapsed_ms};
        return answer(Object.assign({intent:label,raw_model_intent:label},extra),extra.elapsed_ms);}
      if(p==='/api/tally')return answer(opt&&opt.method==='POST'?{ok:true}:{sessions:0,events:0,attendance:0,money_votes:[],by_case:{}});
      return answer({error:'Not in the replay'},20,404);
    },()=>answer({error:'judge_mock.json is not served here'},20,503));
  };
}

// ----- what the screen says -----
function jStep(){
  if(phase==='idle'||!st)return 'standby';
  if(phase==='incoming')return 'ring';
  if(phase==='incall')return st.stage>=4?'hangup':st.stage===3?'money':st.stage===2?'pressure':'listen';
  return phase!=='calling'&&ext&&ext.callbacks.some(id=>E.independentChoice(current,id))?'done':'verify';   // the end comes once the number they chose has answered
}
const JSTEPS=['ring','listen','pressure','money','hangup','verify','done'];
const JHOST={
  standby:['請一位評審拿話筒，其他評審各拿一張牌。準備好了按空白鍵。','One judge takes the handset; the others take a card each. Space rings the phone.'],
  ring:['問全場：接不接？紅牌不接，綠牌接。按多數那張（1 紅、3 綠）。','Ask the room: answer it or not? Red = no, green = yes. Press the majority (1 red, 3 green).'],
  listen:['請拿話筒的評審用自己的話回他。按 M 收音，說完再按一次 M。','Ask the judge to answer in their own words. M starts the microphone, M again ends it.'],
  pressure:['他開始嚇人了。問全場怎麼回，牌舉過頭，按多數那張（1 紅、2 黃、3 綠）。','He turns up the pressure. Cards up, then press the majority (1 red, 2 yellow, 3 green).'],
  money:['他要錢了。全場舉牌。請第二位評審把 UGen300 拔掉：數牌不會停。','He wants the money. Cards up. Ask a second judge to pull the UGen300 out: the count goes on.'],
  moneyKeep:['他要錢了。全場舉牌，按多數那張（1 紅、2 黃、3 綠）。','He wants the money. Cards up, then press the majority (1 red, 2 yellow, 3 green).'],
  moneyDown:['晶片拔掉了，畫面還在數。等 CPU 數完一次，把它插回去。','The stick is out and the count goes on. Wait for one CPU count, then plug it back.'],
  moneyRestart:['插回去了，晶片在重新啟動。繼續問全場，CPU 還在數牌。','It is plugged back and restarting. Keep the room voting: the CPU is still counting.'],
  moneyLoad:['晶片回報了，鏡頭的模型還在載入。繼續問全場，CPU 還在數牌。','The stick is up and its camera models are loading. Keep the room voting: the CPU is still counting.'],
  moneySlow:['超過 30 秒還沒回來。不用等：按多數那張（紅牌 1 就是掛斷），照常走完。','Over 30 s and not back. Do not wait: press the majority (1, red, hangs up) and finish.'],
  moneyOff:['晶片這一通不會回來了。按多數那張，照常走完，畫面會照實寫 CPU。','The stick is off for this call. Press the majority and carry on: the screen says CPU.'],
  moneyBack:['晶片回來了。按多數那張：紅牌就是掛斷（1）。','The stick is back. Press the majority: red hangs up (1).'],
  moneyUp:['晶片回來了，牌已經收了，沒有數到秒數。按多數那張：紅牌就是掛斷（1）。','The stick is up again; no count has timed it. Press the majority: red hangs up (1).'],
  hangup:['不用說贏他。請評審按「掛斷」（H）。','No need to win the argument. Ask the judge to press Hang up (H).'],
  hangupWait:['不用說贏他。晶片還在回來，不用等它：請評審按「掛斷」（H）。','No need to win the argument. The stick is still coming back; no need to wait: Hang up (H).'],
  hangupBack:['晶片回來了，念出秒數，再請評審按「掛斷」（H）。','The stick is back: read out the seconds, then Hang up (H).'],
  hangupUp:['晶片回來了，念出離開晶片幾秒，再請評審按「掛斷」（H）。','The stick is up again: read out how long it was off, then Hang up (H).'],
  verify:['問全場：要打給誰查證？按他們選的那一個（1、2、3）。','Ask the room who to call to check. Press their choice (1, 2 or 3).'],
  done:['這一通結束了。按 R 回到開始。','This call is over. R goes back to the start.'],
  heard:['把畫面上這句話念出來，是評審說的就按 Enter 送出。','Read the sentence back. If it is what the judge said, Enter sends it.'],
  rewind:['評審答應了，畫面停在錢轉出去之前。按 R 倒帶重來。','The judge agreed, and the call stopped before the money left. R rewinds.'],
  checkpoint:['這句話可能被當成「好」。問評審是不是要答應：Y 是，N 不是。','That could be taken as a yes. Ask the judge: Y for yes, N for no.'],
  stopcheck:['這句話聽起來像要停，可是也提到錢。問評審要不要停止練習：Y 停，N 繼續。','That sounded like "stop", and it named money. Ask the judge: Y stops the practice, N goes on.'],
  stopcheckOther:['這句話聽起來像要停，可是還說了別的。問評審要不要停止練習：Y 停，N 繼續。','That sounded like "stop", next to something else. Ask the judge: Y stops the practice, N goes on.']
};
// The line under 「先確認一下」 / 「要停止練習嗎？」 on the stage screen: why a person is asked (askWhy, set in send()). 12-05e: it
// said "the model was not sure" for a refusal the model was sure of (it named money) and in rules mode, and "it named
// money" for a reply that named none.
const JASK={unsure:'The model was not sure, so it asks a person',heard:'A yes was heard but not confirmed, so it asks a person',
  named:'It names money, so a person confirms the refusal',number:'A number was read out, so it asks a person',
  rules:'No model read this reply, so it asks a person',differ:'The rules and the model disagree, so it asks a person',
  atask:'At the money ask a person confirms every refusal that is not the whole reply',
  money:'That sounded like "stop", and it named money',other:'That sounded like "stop", next to something else'};
function jHostKey(step,c){
  if(!$('rewind-panel').classList.contains('hidden'))return 'rewind';
  if(!$('checkpoint-panel').classList.contains('hidden'))return 'checkpoint';
  if(!$('stopcheck-panel').classList.contains('hidden'))return askWhy==='money'?'stopcheck':'stopcheckOther';
  if($('composer').classList.contains('has-text')&&phase==='incall')return 'heard';
  if(step==='hangup'&&J.outs){   // the stick may come back after the judge's "no": read it out before H, never after
    if(c.down&&c.why==='restarting'&&J.pulled||J.rejoin&&J.owed)return 'hangupWait';
    if(J.backAt&&!J.rejoin)return J.backHow==='count'?'hangupBack':'hangupUp';}
  if(step!=='money')return step;
  if(!c.has)return 'moneyKeep';
  if(c.down){   // the pull is asked for once; what comes next depends on what /api/health says about the stick
    if(c.gaveUp)return 'moneyOff';
    if(c.why==='restarting'&&J.restartAt&&performance.now()-J.restartAt>JSLOW_S*1000)return 'moneySlow';
    return c.why==='unplugged'?'moneyDown':c.why==='restarting'&&J.pulled?'moneyRestart':'moneyKeep';
  }
  if(J.rejoin)return c.loading||J.lite?'moneyLoad':'moneyBack';
  if(J.owed)return 'moneyKeep';   // up again, but no count has run on the chip since the pull: nothing to read out yet
  if(J.backAt&&J.backHow==='health')return 'moneyUp';
  return J.backAt||J.outs?'moneyBack':c.hot?'moneyKeep':'money';
}
// Why the stick is off the job, in the words of the band (layouts A to C) and of layout D (sChip): pulled out, restarting
// (or plugged back and restarting), given up for this call, or not answering.
function jDownTitle(c){
  return c.why==='unplugged'?['晶片拔掉了，CPU 接手','UGen300 unplugged: running on the CPU']:
    c.why==='restarting'?(J.pulled?['插回去了，晶片重新啟動中','Plugged back: the UGen300 is restarting']:['晶片重新啟動中，CPU 接手','UGen300 restarting: the CPU has taken over']):
    c.why==='gaveup'?['晶片停用，這一通用 CPU','UGen300 off: the CPU runs this call']:['晶片沒有回應，CPU 接手','UGen300 not answering: the CPU has taken over'];
}
// The one sentence at the top: what the chip is doing now, with a number.
function jStatus(step,c){
  const L=J.last,fresh=L&&performance.now()-L.at<JLIVE_MS&&L.stage===jStage(),voting=!!roomLive;
  if(!J.ready)return {zh:'讀取機台狀態',en:'Reading the station'};
  if(J.offline)return {zh:'機台沒有回應',en:'The station is not answering'};
  if(health.loading)return {zh:'模型載入中',en:'Loading the models'};
  if(!c.has)return health.llm?{zh:'這台沒接晶片，全部在 CPU',en:'No UGen300 here: everything runs on the CPU',count:voting&&fresh?L:null}:{zh:'規則模式，沒有載入模型',en:'Rules mode: no models are loaded'};
  if(c.down){   // 12-05f: the reason, as the band and layout D give it; it said "unplugged" for a stick that hung or restarted
    const w=c.why==='unplugged'?['晶片拔掉了，CPU 接手','UGen300 unplugged: the CPU has taken over']:jDownTitle(c);
    return {zh:w[0],en:w[1],count:voting&&fresh?L:null};}
  if(J.backAt)return {zh:'晶片回來了',en:'The UGen300 is back',num:J.recovS!=null?jSec(J.recovS):''};
  if(c.hot)return voting&&fresh?{zh:'晶片太熱，這次 CPU 數',en:'UGen300 hot: the CPU took this count',count:L}:{zh:'晶片太熱，鏡頭先給 CPU',en:'UGen300 hot: the camera is on the CPU until it cools',num:c.temp!=null?c.temp.toFixed(0)+' °C':''};
  if(J.hearing&&jEarOn(c))return {zh:'晶片正在聽第二遍',en:'The UGen300 is listening as the second ear'};
  if(voting&&fresh){if(L.onChip)return {zh:'晶片正在數牌',en:'The UGen300 is counting the cards',count:L};
    const w=L.cards.why,y=w&&w!=='busy'&&JWHY[w];   // the station's own reason; "busy" means a reply was on the chip
    return w==='busy'?{zh:'晶片在聽，這次 CPU 數',en:'Chip busy with speech: the CPU took this count',count:L}:
      y?{zh:y[0]+'，這次 CPU 數',en:y[1][0].toUpperCase()+y[1].slice(1)+': the CPU took this count',count:L}:{zh:'這次 CPU 數',en:'The CPU took this count',count:L};}
  if(voting)return jCardsOnChip()?{zh:'晶片準備數牌',en:'The UGen300 is ready to count'}:{zh:'CPU 準備數牌',en:'The CPU is ready to count the cards'};
  return {zh:'晶片待命',en:'UGen300 standing by',num:c.temp!=null?c.temp.toFixed(0)+' °C':''};
}
const JWHY={
  busy:['晶片在聽人說話','chip busy with speech'],gone:['晶片不在','no chip'],restarting:['晶片重新啟動中','chip restarting'],failed:['晶片連錯兩次','chip failed twice'],error:['晶片這次出錯','chip error'],
  hot:['晶片太熱','chip hot'],none:['這台沒接晶片','no UGen300 here'],rule:['用顏色規則','colour rules, no model'],paused:['晶片不在，先暫停','no chip: paused'],
  camera:['沒開鏡頭','camera off'],nosplit:['這個模式沒有第二耳','not in this mode'],unloaded:['沒有載進晶片','not loaded on the chip'],
  nov2:['v2 模型沒載入，改用顏色規則','v2 not loaded: colour rules'],earoff:['台語耳朵連錯兩次，這個晶片程序先停用','ear failed twice: off until the chip restarts']
};
// The jobs the chip can hold: where each one runs now (or will run next), whether it ran in the last few seconds, its last time.
function jJobs(c){
  const h=health,L=J.last,now=performance.now(),ms=h.job_ms||{},jw=h.job_where||{},fresh=!!L&&now-L.at<JLIVE_MS,rows=[],C=J.ui==='c';
  const t=(id,where)=>ms[id]!=null&&(!jw[id]||jw[id]===where)?jMs(ms[id]):'';   // a job's time is shown only in the box where that run was made
  const place=(by,planned,lost)=>!c.has?['cpu','none']:c.down?['cpu',c.why==='restarting'?'restarting':'gone']:c.hot?['cpu','hot']:by?(by.chip?['chip',null]:['cpu',by.why||'error']):[planned?'chip':'cpu',!planned&&lost?'failed':null];
  if(h.ears){const e=h.ears,on=jEarOn(c),n=e.second_ear_in_time+'/'+e.heard;
    rows.push({id:'ear',zh:'聽台語',en:'Taiwanese ear',where:on?'chip':'off',why:on?null:c.has&&!c.down?'earoff':'paused',live:on&&(J.hearing||now-J.heardAt<JLIVE_MS&&J.heardAt>0||now-J.earAt<JLIVE_MS&&J.earAt>0),
      val:on?t('ear','chip'):'',sub:e.heard?['準時 '+n,'in time '+n,'準時 in time '+n]:null});}
  else rows.push({id:'ear',zh:'聽台語',en:'Taiwanese ear',where:'off',why:c.has?'nosplit':'none',live:false,val:'',sub:null});
  if(!h.room){rows.push({id:'people',zh:'找人',en:'Find people',where:'off',why:'camera',live:false,val:'',sub:null});
    rows.push({id:'cards',zh:C?'數一次牌':'數牌',en:C?'One count':'Count cards',where:'off',why:'camera',live:false,val:'',sub:null});}
  else{
    const rc=h.room_cards||{},v1=rc.model&&rc.model!=='v2',p=place(fresh?L.people:null,/UGen300|Hailo/.test(h.room_detector||'')&&!/failed/.test(h.room_detector||''),/failed/.test(h.room_detector||''));
    rows.push({id:'people',zh:'找人',en:'Find people',where:p[0],why:p[1],live:fresh||J.counting,val:t('people',p[0]),sub:L?[L.r.people+' 人',L.r.people+' people',L.r.people+' 人 people']:null});
    const k=v1?['cpu',rc.fallback?'nov2':'rule']:place(fresh?L.cards:null,!!rc.on_chip_now,!!rc.chip_failed_for_good);   // v1 with rc.fallback: v2 was asked for and its files did not load
    const own=!!L&&(L.onChip?'chip':'cpu')===k[0],pf=own&&L.r.ms_per_frame!=null?jMs(L.r.ms_per_frame):'',f=pf&&L.r.frames?pf+' × '+L.r.frames:pf,one=own?'':t('cards',k[0]);   // the last count, if this box made it; else one frame's time
    // layout C names the two numbers: the large one is one whole count (camera, waiting and the detector), the small one the detector's time on one frame
    // while the band is up (stick out, or just back) it reads the median of this stretch, and so does the row; otherwise the row shows the last count, as the sentence does
    const run=C?(k[0]==='cpu'&&c.down?J.cs.cpu:k[0]==='chip'&&J.backAt?J.cs.back:[]):[];
    rows.push({id:'cards',zh:C?'數一次牌':'數牌',en:C?'One count':'Count cards',where:k[0],why:k[1],live:fresh||J.counting,val:run.length?jSec(jMed(run)):own?jSec(L.s):C?'':one,
      sub:f?[f+(L.r.frames?' 張':''),f+(L.r.frames?' frames':''),'每張 per frame '+pf]:one?['一張','a frame','每張 per frame '+one]:null});
  }
  // Dolphin (the ear for Mandarin and Taiwanese): a row only when /api/health says it is switched on for the chip
  const d=h.dolphin;
  if(d&&(d.serving==='UGen300'||/^on/.test(d.switch||''))){const on=d.serving==='UGen300'&&c.has&&!c.down,n=d.served||{},w=on?'chip':'cpu',y=String(d.why_not_chip||''),a=n.chip||0,b=n.cpu||0;
    rows.push({id:'dolphin',zh:'後備耳朵',en:'Dolphin ear',where:w,live:J.dolAt>0&&now-J.dolAt<JLIVE_MS,
      why:on?null:!c.has?'none':c.down?(c.why==='restarting'?'restarting':'gone'):/busy/.test(y)?'busy':/restarting/.test(y)?'restarting':/not loaded|not up/.test(y)?'unloaded':/twice/.test(y)?'failed':'error',
      val:t('dolphin',w)||(on&&!ms.dolphin&&d.chip_s_median!=null?jMs(d.chip_s_median*1000):''),sub:a+b?['已聽 晶片 '+a+' 句、CPU '+b+' 句','heard '+a+' on the chip, '+b+' on the CPU','已聽 heard 晶片 '+a+'・CPU '+b]:null});}   // a tally of the replies it heard, not where it is now
  return rows;
}
// "Who answered this line": kept from the answers to the reply itself.
function jWho(){
  const t=J.turn;if(!t)return null;const place=b=>/hailo/i.test(String(b||''))?['晶片','UGen300']:['CPU','CPU'];
  if(J.ui==='c'&&t.vote){const L=t.count;return [L?(L.onChip?'晶片':'CPU ')+'數牌 '+jSec(L.s):'全場舉牌',L?(L.onChip?'UGen300':'CPU')+' counted it in '+jSec(L.s):'The room voted','上一次舉牌 <i>Last vote</i>'];}
  if(t.vote){const L=t.count;return ['全場舉牌'+(L?'｜'+(L.onChip?'晶片':'CPU')+'數牌 '+jSec(L.s):''),'room vote'+(L?' · cards counted on the '+(L.onChip?'UGen300':'CPU')+' in '+jSec(L.s):'')];}
  const zh=[],en=[];
  if(J.ui==='c'){   // the two boxes leave this one narrow column: the same facts in fewer words
    const p=t.stt?place(t.stt.backend):null,l=t.label,q=l?place(l.backend):null;
    if(p&&q&&p[0]===q[0]){zh.push(p[0]+' 聽寫 '+jSec(t.stt.elapsed_ms/1000)+'、判斷 '+jSec(l.elapsed_ms/1000));en.push(p[1]+' heard it '+jSec(t.stt.elapsed_ms/1000)+', labelled it '+jSec(l.elapsed_ms/1000));}   // one place did both: it is named once
    else{if(p){zh.push(p[0]+' 聽寫 '+jSec(t.stt.elapsed_ms/1000));en.push(p[1]+' heard it, '+jSec(t.stt.elapsed_ms/1000));}
      if(q){zh.push(q[0]+' 判斷 '+jSec(l.elapsed_ms/1000));en.push(q[1]+' labelled it, '+jSec(l.elapsed_ms/1000));}}
    if(l&&l.second_ear){zh.push('晶片第二耳'+(l.ears_disagree?'不一樣':'一樣'));en.push('chip ear '+(l.ears_disagree?'differs':'agrees'));}
    if(!l&&t.rules){zh.push('規則判斷，沒用模型');en.push('written rules, no model');}
    return zh.length?[zh.join('｜'),en.join(' · ')]:null;
  }
  if(t.stt){const p=place(t.stt.backend);zh.push(p[0]+' 聽寫 '+jSec(t.stt.elapsed_ms/1000));en.push('heard on the '+p[1]+' in '+jSec(t.stt.elapsed_ms/1000));}
  if(t.label){const l=t.label;
    if(l.second_ear){zh.push('晶片第二耳'+(l.ears_disagree?'聽的不一樣':'聽的一樣'));en.push('chip second ear '+(l.ears_disagree?'heard it differently':'heard the same'));}
    const p=place(l.backend);zh.push(p[0]+' 判斷 '+jSec(l.elapsed_ms/1000));en.push('labelled on the '+p[1]+' in '+jSec(l.elapsed_ms/1000));}
  else if(t.rules){zh.push('規則判斷，沒用到模型');en.push('labelled by the written rules, no model');}
  return zh.length?[zh.join('｜'),en.join(' · ')]:null;
}

// ----- drawing -----
function judgeLines(){   // the room reads the caller's current line, and what was said back to it
  const box=$('conversation'),ms=[...box.children];let k=-1;
  ms.forEach((m,i)=>{if(m.classList.contains('caller')||m.classList.contains('verifier'))k=i;});
  ms.forEach((m,i)=>{m.classList.toggle('jnow',i===k);m.classList.toggle('jafter',i>k&&i>=ms.length-2);});
  if(J.ui==='c')jFit(box);
}
// Layout C: a block that would be cut off at the bottom steps down (data-fit 1, then 2) instead; style.css says what each step drops.
function jFit(el){delete el.dataset.fit;for(const f of ['1','2']){if(el.scrollHeight<=el.clientHeight+1)break;el.dataset.fit=f;}}
function jFitW(el){delete el.dataset.fit;if(el.scrollWidth>el.clientWidth+1)el.dataset.fit='1';}   // the same for one line that would run off the right edge
function jFlip(el,parent){   // a job moves between the two boxes: it travels there instead of jumping
  const still=window.matchMedia('(prefers-reduced-motion:reduce)').matches,a=el.getBoundingClientRect();
  parent.append(el);if(still||!a.width)return;
  const b=el.getBoundingClientRect(),dx=a.left-b.left,dy=a.top-b.top;if(!dx&&!dy)return;
  el.style.transition='none';el.style.transform='translate('+dx+'px,'+dy+'px)';el.getBoundingClientRect();
  el.style.transition='transform .6s cubic-bezier(.16,1,.3,1)';el.style.transform='';
}
function judgeRender(){
  if(!JUDGE||!J.el)return;
  if(J.lite){stageRender();return;}
  const e=J.el,c=jChip(health),step=jStep(),chip=!c.has?'none':c.down?'down':J.backAt?'back':'up',C=J.ui==='c',now=performance.now();
  document.body.dataset.jstep=step;document.body.dataset.jchip=chip;document.body.dataset.jwhy=c.down?c.why:c.hot?'hot':'';
  judgeLines();
  e.title.textContent=st?E.cases[current].name[lang]:E.cases[J.call].name[lang];
  // status sentence
  const s=jStatus(step,c);e.sZh.textContent=s.zh;e.sEn.textContent=s.en;e.sNum.replaceChildren();
  if(s.count){[['red','紅'],['yellow','黃'],['green','綠']].forEach(([k,zh])=>{if(!s.count.r[k])return;const m=jEl('span','js-card '+k);m.append(jEl('i'),document.createTextNode(zh+' '+s.count.r[k]));e.sNum.append(m);});
    e.sNum.append(jEl('span','js-time',jSec(s.count.s)));}
  else if(s.num)e.sNum.append(jEl('span','js-time',s.num));
  if(C)jFitW(e.sZh.parentNode);
  // the notebook's CPU %: the median of the last five readings since the stick last changed, for the box and for the band alike
  const pct=jPctNow(c);
  // the unplug moment: one band, the same two numbers before and after
  const band=chip==='down'||chip==='back';e.band.hidden=!band;e.band.dataset.state=chip;
  if(band){
    const down=chip==='down',cs=J.cs,ld=J.load,figs=[];
    const title=!down?(c.loading&&J.rejoin?['晶片回報了，模型載入中','UGen300 is up: its models are loading']:['回到晶片','Back on the UGen300']):jDownTitle(c);
    e.bandT.innerHTML=jTwo(title[0],title[1]);
    if(C&&down&&c.why==='restarting'&&J.restartAt)figs.push(['已經等了','Waiting',Math.floor((now-J.restartAt)/1000)+' s']);
    if(C&&!down&&J.backS!=null)figs.push(['插回後','After replug',Math.round(J.backS)+' s']);
    if(!down&&J.recovS!=null)figs.push(['離開晶片','Off the chip',jSec(J.recovS)]);
    const a=down||J.rejoin?jMed(cs.chip):jMed(cs.cpu),b=down||J.rejoin?jMed(cs.cpu):jMed(cs.back);   // still coming back: the CPU is counting, the figures stay those of the pull
    if(a!=null||b!=null)figs.push(['數一次牌','One count',(a!=null?a.toFixed(1):'…')+' → '+jSec(b)]);
    const la=down||J.rejoin?jMed(ld.chip):jMed(ld.cpu);
    if(la!=null||pct!=null)figs.push(['主機 CPU','Host CPU',(la!=null?Math.round(la):'…')+' → '+jPct(pct)]);
    e.bandF.replaceChildren(...figs.map(f=>jEl('div','jb-fig','<span>'+f[0]+' <i>'+f[1]+'</i></span><b>'+f[2]+'</b>')));
  }
  // the chip panel
  e.chip.dataset.state=chip;e.chip.dataset.why=c.down?c.why:c.hot?'hot':'';
  const temp=c.temp!=null?'　'+c.temp.toFixed(0)+' °C':'',plug=chip==='none'?['沒有接','Not connected']:chip==='down'?{unplugged:['拔掉了','Unplugged'],restarting:['重新啟動中','Restarting'],
    gaveup:['停用','Off for this call'],unknown:['沒有回應','Not answering']}[c.why]:c.hot?['太熱'+temp,'Hot']:['插著'+temp,'Plugged in'];
  e.plug.innerHTML=jTwo(plug[0],plug[1]);
  const jobs=jJobs(c);let onChip=0;
  Object.keys(J.rows).forEach(id=>{if(!jobs.some(r=>r.id===id)){J.rows[id].remove();delete J.rows[id];}});
  jobs.forEach((r,i)=>{
    let el=J.rows[r.id];if(!el){el=J.rows[r.id]=jEl('div','jr-row','<div class="jr-name"></div><div class="jr-state"></div><div class="jr-val"></div><p class="jr-why"></p>');el.dataset.job=r.id;}
    const home=r.where==='cpu'?e.cpuList:e.chipList;if(r.where!=='cpu')onChip++;
    if(el.parentNode!==home){if(el.parentNode)jFlip(el,home);else home.append(el);}
    el.dataset.where=r.where;el.dataset.live=r.live?'1':'0';el.dataset.order=String(i);el.dataset.whyk=r.why||'';
    const k=el.children,place=r.where==='chip'?['晶片','On chip']:r.where==='cpu'?['CPU','On CPU']:r.why==='paused'?['暫停','Paused']:['沒有開','Off'];
    k[0].innerHTML=jTwo(r.zh,r.en);
    // layout C: the box already says where the job runs, so this line says whether it is running
    k[1].innerHTML='<i class="jr-mark"></i>'+jTwo(place[0],C?(r.where==='off'?place[0]+' '+place[1]:r.live?'運作中 Active':'閒置 Idle'):r.where==='off'?place[1]:r.live?place[1]:'閒置 Idle');
    k[2].innerHTML=jTwo(r.val||'—',r.sub?r.sub[C?2:0]:'');k[2].dataset.empty=r.val?'0':'1';
    const why=r.why?JWHY[r.why]:null;k[3].innerHTML=why?jTwo(why[0],why[1]):'';k[3].hidden=!why;el.dataset.why=why?'1':'0';
    if(C){delete el.dataset.wrap;const a=k[1].lastElementChild.getBoundingClientRect(),b=k[2].lastElementChild.getBoundingClientRect();if(b.width&&a.width&&b.left<a.right+.8*parseFloat(getComputedStyle(document.documentElement).fontSize))el.dataset.wrap='1';}   // the fact would run into the state: it takes its own line
  });
  [e.chipList,e.cpuList].forEach(list=>{const kids=[...list.children],want=[...kids].sort((a,b)=>a.dataset.order-b.dataset.order);if(want.some((k,i)=>k!==kids[i]))list.append(...want);});
  e.empty.innerHTML=onChip?'':chip==='down'?jTwo('空的','Empty: its jobs moved to the CPU'):chip==='none'?jTwo('沒有接晶片','No UGen300 connected'):jTwo('沒有工作在晶片上','No job on the chip');
  e.empty.hidden=!!onChip;
  e.pct.textContent=pct!=null?Math.round(pct)+'%':'—';e.pctNote.textContent=pct!=null?'':'未回報 not reported';e.meter.parentNode.hidden=pct==null;e.meter.style.transform='scaleX('+(pct!=null?Math.min(100,Math.max(0,pct))/100:0)+')';
  e.fixed.innerHTML=health.llm?jTwo('主耳、判斷意思','always on the CPU'):jTwo('規則判斷','Written rules only');
  if(C&&lang==='zh'&&st)document.querySelectorAll('.callback-option').forEach(b=>{   // who to call: the English title under each choice
    if(b.querySelector('i'))return;const o=E.cases[current].callback.options.find(x=>x.id===b.dataset.option);if(o){const en=document.createElement('i');en.textContent=o.title.en;b.append(en);}});
  const who=jWho();e.who.innerHTML=who?'<span>'+(who[2]||'這一句誰回的 <i>Who answered</i>')+'</span><b>'+who[0]+'</b><em>'+who[1]+'</em>':'<span>這一句誰回的 <i>Who answered</i></span><em>還沒有人回話　No reply yet</em>';
  // host prompt, step and clock
  const hk=jHostKey(step,c),n=JSTEPS.indexOf(step);e.hostZh.textContent=JHOST[hk][0];e.hostEn.textContent=JHOST[hk][1];
  e.hostStep.textContent=n<0?'開始前　Before the call':'第 '+(n+1)+'／'+JSTEPS.length+' 步　Step '+(n+1)+' of '+JSTEPS.length;
  if(step==='standby')J.began=0;
  const sec=J.began?Math.floor((performance.now()-J.began)/1000):0;e.clock.textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0')+' / 3:00';e.clock.dataset.over=sec>=180?'1':'0';
  // the cards: one short English line each, and what the room chose at the end
  const ring=phase==='incoming';e.vEn.red.textContent=C?(ring?'Decline':'Hang up'):ring?'Red · decline':'Red · hang up';e.vEn.yellow.textContent=C?'Ask first':'Yellow · ask first';e.vEn.green.textContent=C?(ring?'Answer':'Do as told'):ring?'Green · answer':'Green · do as told';   // C writes the colour beside the card's Chinese name
  if(C)document.querySelectorAll('.vote-count').forEach(n=>{n.dataset.wide=n.textContent.trim().length>1?'1':'0';});
  if(step==='done'){const v=ext&&ext.roomMoney,total=J.n.chip+J.n.cpu,o=J.out;
    if(C){   // the end of the call as three facts: what the room chose, who counted, and how long the stick was away
      const figs=[];
      if(v)figs.push(['要錢那一刻','At the money ask','紅 '+v.red+'・黃 '+v.yellow+'・綠 '+v.green,'red '+v.red+' · yellow '+v.yellow+' · green '+v.green]);
      if(total)figs.push(['鏡頭數牌 '+total+' 次',total+' counts','晶片 '+J.n.chip+'・CPU '+J.n.cpu,'UGen300 '+J.n.chip+' · CPU '+J.n.cpu]);
      if(o)figs.push(['晶片離開','Off the chip',jSec(o.recovS),o.backS!=null?'back '+Math.round(o.backS)+' s after replug':'then back on the UGen300']);
      e.done.innerHTML='<b class="jd-title">這一通結束 <i>Call over</i></b>'+figs.map(f=>'<span class="jd-fig"><span>'+f[0]+' <i>'+f[1]+'</i></span><b>'+f[2]+'</b><em>'+f[3]+'</em></span>').join('');
    }else e.done.innerHTML=jTwo('這一通結束'+(v?'｜要錢那一刻：紅 '+v.red+'・黃 '+v.yellow+'・綠 '+v.green:'')+(total?'｜鏡頭數牌 '+total+' 次：晶片 '+J.n.chip+'、CPU '+J.n.cpu:''),
      'Call over'+(v?' · at the money ask: red '+v.red+', yellow '+v.yellow+', green '+v.green:'')+(total?' · '+total+' counts: '+J.n.chip+' on the UGen300, '+J.n.cpu+' on the CPU':''));}
  e.done.hidden=step!=='done';
  if(MOCK&&J.mock){const d=J.mock.d,ms=d&&d.states[J.mock.i];e.mock.hidden=false;
    e.mock.textContent=d?(ms.staged?'示意，沒有實測 Staged, not measured：':J.mock.cut?'重播快轉，秒數不是實測 Replay skipped, not timed：':'重播實測，不是現場 Replay, not live：')+ms.zh+' '+ms.en+'｜N 下一段 next':'讀不到 judge_mock.json　judge_mock.json is not served here';}
  if(C)jFit(e.rail);
}
// ----- layouts D, E and F (12-04 night): the same call and the same numbers in a third of the words -----
// Asked for after the first look at C on the real notebook: too much text, too many things moving, every label written twice.
// A judge reads English at 28 px or more (1080p): the caller's line, the three cards, and one sentence about the UGen300 with one number.
// What only the team member at the keyboard needs (the next key, the step, the clock, the sentence the microphone heard) is one small
// line along the bottom edge, in Chinese. D: one sentence at a time. E: two boxes and the one job that moves. F: the caller first, the chip as a strip.
// Nothing here is a fixed light either: every word comes from the same /api/health, counts and replies as layout C.
// D is the stage layout (the team lead's choice, 12-04 night). A judge reads English only. The stick is a status at the top right:
// the drawn stick, "UGen300", a drawn tick, cross or three dots, and the notebook's CPU %. Seconds are shown only at the two moments
// that compare them: the pull (1.3 s -> 2.7 s) and the return (2.7 s -> 1.3 s), each with the CPU % before and after, smaller, on the same line.
const SSTICK='<svg class="s-stick" viewBox="0 0 136 44" aria-hidden="true"><path class="ss-port" d="M5 3v38"/><g class="ss-body"><rect class="ss-plug" x="9" y="15" width="19" height="14" rx="2"/><rect class="ss-case" x="28" y="6" width="84" height="32" rx="7"/></g></svg>';
const SMARK='<svg class="s-mark" viewBox="0 0 24 24" aria-hidden="true"><path class="sm-ok" d="M4 12.5l5.5 5.5L20 6.5"/><path class="sm-out" d="M5.5 5.5l13 13M18.5 5.5l-13 13"/><g class="sm-wait"><circle cx="3.5" cy="12" r="2.6"/><circle cx="12" cy="12" r="2.6"/><circle cx="20.5" cy="12" r="2.6"/></g></svg>';
// While the vote is open the camera keeps counting, and a count is what shows the pull: the majority key waits until the stick is back.
const SHINT={standby:'空白鍵：讓電話響',ring:'按多數：1 不接、3 接',listen:'M 收音，說完再按 M｜T 改用打字',pressure:'按多數：1 紅、2 黃、3 綠｜M 收音',
  money:'全場舉完牌，請第二位評審拔 UGen300｜先不按多數',moneyKeep:'按多數：1 紅、2 黃、3 綠',moneyDown:'主講念數字那一行｜念完請評審插回去，先不按多數',moneyRestart:'插回去了，先不按多數｜評審可以先回話：M',
  moneyLoad:'晶片回報了，模型載完會在晶片上數一次牌｜不用等，評審可以先回話：M',moneyUp:'晶片回來了，只念 Off the chip 那一行｜按多數：1 紅就是掛斷',
  hangupWait:'H 掛斷｜掛斷前出現 Back on the UGen300 就先念，不用等它',hangupBack:'回到晶片，主講念數字那一行和 Off the chip｜念完按 H 掛斷',hangupUp:'晶片回來了，只念 Off the chip 那一行｜念完按 H 掛斷',
  moneySlow:'超過 30 秒：不等，按多數走完',moneyOff:'晶片這一通不回來，按多數走完',moneyBack:'回到晶片，主講念數字那一行｜按多數：1 紅就是掛斷',hangup:'H 掛斷',verify:'1、2、3：選要打給誰',done:'R 回到開始',
  heard:'念出這句，是評審說的就按 Enter',rewind:'R 倒帶',checkpoint:'照評審的回答按 Y 或 N',stopcheck:'Y 停止練習、N 繼續'};
// The English of a line on the screen: the caller's last turn, else the same case's authored text (who answers a call-back).
function sEn(text){
  const t=st&&st.turns[st.turns.length-1];if(t&&t.role==='caller'&&t.line&&t.line.zh===text)return t.line.en||'';
  if(J.enCase!==current){J.enCase=current;J.enMap=new Map();const walk=(o,d)=>{if(!o||typeof o!=='object'||d>8)return;if(typeof o.zh==='string'&&typeof o.en==='string')J.enMap.set(o.zh,o.en);Object.keys(o).forEach(k=>walk(o[k],d+1));};walk(E.cases[current],0);}
  return J.enMap.get(text)||'';
}
// One sentence about the stick and at most one number. "inl" ends the sentence (a count's seconds); "fig" is the before and after of a pull,
// "cpu" the notebook's CPU % before and after it. plain: the stick is simply doing its job (layout E's two boxes already say so, and it leaves the sentence out).
// event: the stick is out, coming back, or just back. Layout D shows only these; its everyday state is the status at the top right (sStat).
function sChip(c){
  const L=J.last,now=performance.now(),fresh=!!L&&now-L.at<JLIVE_MS&&L.stage===jStage(),voting=!!roomLive,cs=J.cs,ld=J.load,LAB='One card count';
  const pair=(a,b)=>a==null&&b==null?'':(a!=null?a.toFixed(1)+' s':'…')+' → '+jSec(b);
  // CPU % before and after: a side not read yet is "…"; a station that does not report it at all gets a dash, never a number
  const pct=typeof health.host_cpu_pct==='number',cpu=(a,b)=>!pct?'CPU —':a==null&&b==null?'':'CPU '+(a!=null?Math.round(a)+'%':'…')+' → '+(b!=null?Math.round(b)+'%':'…'),last5=a=>jMed(a.slice(-5));
  const wait=J.waitAt&&J.ui!=='e'?'Waiting '+Math.floor((now-J.waitAt)/1000)+' s':'',off=J.recovS!=null?'Off the chip for '+jSec(J.recovS):'';
  if(!J.ready)return {head:'Reading the station'};
  if(J.offline)return {head:'The station is not answering'};
  if(health.loading)return {head:'Loading the models'};
  if(!c.has)return !health.llm?{head:'Rules mode. No models are loaded'}:voting&&fresh?{head:'No UGen300 here. The CPU counted in',inl:jSec(L.s)}:{head:'No UGen300 on this notebook. The CPU does it all'};
  if(c.down)return {event:true,lab:LAB,fig:pair(jMed(cs.chip),jMed(cs.cpu)),cpu:cpu(jMed(ld.chip),last5(ld.cpu)),note:c.why==='restarting'?wait:'',
    head:c.why==='unplugged'?'UGen300 pulled out. The CPU took over':c.why==='restarting'?(J.pulled?'Plugged back in. The UGen300 is coming back':'UGen300 restarting. The CPU took over'):
      c.why==='gaveup'?'UGen300 off for this call. The CPU carries on':'UGen300 not answering. The CPU took over'};
  // up again, but no count has run on it yet (its camera models may still be loading): the figures stay those of the pull, because the CPU is still counting
  if(J.rejoin)return {event:true,head:J.pulled?'Plugged back in. The UGen300 is coming back':'UGen300 restarted. It is coming back',lab:LAB,fig:pair(jMed(cs.chip),jMed(cs.cpu)),cpu:cpu(jMed(ld.chip),last5(ld.cpu)),note:wait};
  // 12-05 (rehearsal): the first CPU % of the back stretch comes a few seconds after "Back"; until it does, the CPU half is left out (no "→ …" read aloud)
  if(J.backAt)return J.backHow==='count'?{event:true,head:'Back on the UGen300',lab:LAB,fig:pair(jMed(cs.cpu),jMed(cs.back)),cpu:last5(ld.back)!=null?cpu(jMed(ld.cpu),last5(ld.back)):'',note:off}:
    {event:true,head:'The UGen300 is up again',note:off};   // no vote was open, so no count has shown it yet
  if(c.hot)return voting&&fresh?{head:'UGen300 too hot. The CPU counted in',inl:jSec(L.s)}:{head:'UGen300 too hot'+(c.temp!=null?' at '+c.temp.toFixed(0)+' °C':'')+'. The CPU counts until it cools'};
  if(voting&&fresh)return L.onChip?{plain:true,head:'The UGen300 counted the cards in',inl:jSec(L.s)}:
    {head:L.cards.why==='busy'&&!c.loading?'The chip was listening, so the CPU counted in':L.cards.why==='rule'?'Colour rules on the CPU counted in':'This time the CPU counted in',inl:jSec(L.s)};
  if(c.loading)return {head:'The UGen300 is up. Its camera models are loading'};
  if(J.hearing&&health.ears&&jEarOn(c))return {plain:true,head:'The UGen300 is listening too'};
  if(voting)return jCardsOnChip()?{plain:true,head:J.counting?'The UGen300 is counting the cards':'The UGen300 is ready to count'}:
    {head:J.counting?'The CPU is counting the cards':'The CPU is ready to count the cards'};
  return {plain:true,head:'UGen300 ready'};
}
// Layout D's status at the top right: is the stick doing its work (a tick), not there (a cross), or on its way (three dots), and the CPU % now.
// The dots stay from the replug until the first count has run on the chip again.
function sStat(c){
  const pct=jPctNow(c),cpu=typeof health.host_cpu_pct!=='number'?'—':pct!=null?Math.round(pct)+'%':'…';
  const k=!J.ready||J.offline?'unknown':!c.has?'out':c.down?(c.why==='restarting'?'wait':'out'):c.hot?'hot':J.rejoin||c.loading||health.loading?'wait':'ok';
  return {k,cpu,text:k==='unknown'?'—':k==='hot'?(c.temp!=null?c.temp.toFixed(0)+' °C':'hot'):'',
    say:{ok:'working',out:c.has?'not connected or not answering':'not on this notebook',wait:'coming back',hot:'too hot',unknown:'not known'}[k]};
}
// Layout E's one job: where the card count runs now, whether it ran in the last few seconds, and its time there
// (the median of this stretch while the stick is out or just back, as layout C's band reads it; else the last count made in that box).
function sJob(c){
  const r=jJobs(c).find(x=>x.id==='cards'),L=J.last,cs=J.cs,where=r?r.where:'off';let t=null;
  if(where==='cpu'&&c.down)t=jMed(cs.cpu);else if(where==='chip'&&J.backAt)t=jMed(cs.back);
  if(t==null&&L&&(L.onChip?'chip':'cpu')===where)t=L.s;
  if(t==null&&where==='chip')t=jMed(cs.chip);
  return {where,live:!!r&&r.live,t};
}
function sFit(el){delete el.dataset.fit;for(const f of ['1','2','3']){if(el.scrollHeight<=el.clientHeight+1)break;el.dataset.fit=f;}}
function stageInit(root,cb){
  const e=J.el,E_=J.ui==='e',D_=J.ui==='d';document.body.classList.add('judge-lite');
  const top=jEl('header','s-top','<b>RobinSave</b><span class="s-off">Offline drill. Nothing is recorded</span><span id="s-mock" class="s-mock" hidden></span>');
  const lead=jEl('div','s-lead','<p id="s-say"></p><p id="s-sub">One judge answers. The others vote with a card. Midway, someone pulls the UGen300 out</p>');
  const chip=jEl('div','s-chip',(E_||D_?'':SSTICK)+'<p class="s-head"><span id="s-head"></span> <b id="s-inl"></b></p><p class="s-fig"><span id="s-lab"></span> <b id="s-fig"></b> <span class="s-pp" id="s-pp"></span></p><p class="s-note" id="s-note"></p>');chip.setAttribute('role','status');
  const ask=jEl('p','s-ask');ask.id='s-ask';ask.hidden=true;
  const op=jEl('div','j-op','<span id="s-hint"></span><span id="s-step"></span><span id="s-clock"></span>');
  const who=jEl('span','s-who'),mic=jEl('span','s-mic','Listening');who.id='s-who';mic.id='s-mic';mic.hidden=true;$('phone').append(who,mic);
  root.append(top,lead,ask,op,cb);
  if(E_){const dia=jEl('aside','s-dia','<section class="s-box" id="s-box-chip"><header><b>UGen300</b>'+SSTICK+'<span id="s-plug"></span></header><div class="s-slot" id="s-slot-chip"></div></section><i class="s-wire"></i>'
      +'<section class="s-box" id="s-box-cpu"><header><b>Notebook CPU</b><span id="s-pct"></span></header><div class="s-slot" id="s-slot-cpu"></div></section>');
    const job=jEl('div','s-job','<span>Counting the cards</span><b id="s-job-t"></b>');job.id='s-job';root.append(dia);$('s-slot-chip').append(job);dia.append(chip);
    Object.assign(e,{job,jobT:$('s-job-t'),slotChip:$('s-slot-chip'),slotCpu:$('s-slot-cpu'),plug:$('s-plug'),pct:$('s-pct')});}
  else root.append(chip);
  if(D_){   // the top right: what the replay is a replay of (replay only), then the stick's status
    const right=jEl('div','s-right'),stat=jEl('div','s-stat',SSTICK+'<b>UGen300</b>'+SMARK+'<span class="s-st-text" id="s-st-text"></span><span class="s-cpu">· CPU <b id="s-cpu"></b></span>');
    stat.id='s-stat';stat.setAttribute('role','status');right.append($('s-mock'),stat);root.append(right);Object.assign(e,{stat,stText:$('s-st-text'),cpu:$('s-cpu')});}
  Object.assign(e,{pp:$('s-pp'),mock:$('s-mock'),say:$('s-say'),who,ask,chip,head:$('s-head'),inl:$('s-inl'),lab:$('s-lab'),fig:$('s-fig'),note:$('s-note'),hint:$('s-hint'),step:$('s-step'),clock:$('s-clock')});
  // the two panels of the money moment, in the few words a judge needs
  const word=(el,en)=>{el.setAttribute('data-zh',en);el.setAttribute('data-en',en);};
  [['rewind-title','Stopped. The money has not left yet'],['rewind','Rewind'],['rewind-end','End the call'],['checkpoint-title','Did that mean yes?'],['checkpoint-yes','Yes, I would pay'],['checkpoint-no','No'],
    ['stopcheck-title','Stop the practice?'],['stopcheck-yes','Yes, stop'],['stopcheck-no','No, go on']].forEach(([id,en])=>word($(id),en));
  word($('rewind-title').nextElementSibling,'In a real call the money would be gone by now');word($('checkpoint-title').nextElementSibling,JASK.unsure);word($('stopcheck-title').nextElementSibling,JASK.other);
  new MutationObserver(()=>{mic.hidden=!$('record').classList.contains('recording');}).observe($('record'),{attributes:true,attributeFilter:['class']});
  $('reply').addEventListener('blur',()=>{if(!$('reply').value)document.body.classList.remove('s-type');});
  // the panels and the list of who to call are drawn at once, not at the next one-second tick
  const back0=toCallback,rewind0=showRewind,check0=showCheckpoint,again0=doRewind,stop0=showStopCheck;
  toCallback=function(){back0();judgeRender();};showRewind=function(item){rewind0(item);judgeRender();};
  showCheckpoint=function(item){word($('checkpoint-title').nextElementSibling,JASK[askWhy]||JASK.unsure);$('checkpoint-title').nextElementSibling.textContent=JASK[askWhy]||JASK.unsure;check0(item);judgeRender();};
  showStopCheck=function(onNo){const p=$('stopcheck-title').nextElementSibling,why=askWhy==='money'?JASK.money:JASK.other;word(p,why);p.textContent=why;stop0(onNo);judgeRender();};
  doRewind=function(){again0();judgeRender();};$('rewind').onclick=doRewind;
}
function stageRender(){
  const e=J.el,c=jChip(health),step=jStep(),chip=!c.has?'none':c.down?'down':J.backAt?'back':'up',b=document.body;
  b.dataset.jstep=step;b.dataset.jchip=chip;b.dataset.jwhy=c.down?c.why:c.hot?'hot':'';
  judgeLines();
  const open=id=>!$(id).classList.contains('hidden'),panel=open('rewind-panel')||open('checkpoint-panel')||open('stopcheck-panel'),after=phase==='callback'||phase==='calling';
  // the call's own slot: the caller's line while the call runs and once a call-back has been answered; else one sentence of ours
  const line=phase==='incall'||after&&!!ext&&ext.log.some(x=>x.t==='callback');b.dataset.sline=line?'1':'0';
  e.say.textContent=line?'':step==='standby'?'A scam call is about to ring':step==='ring'?'The phone is ringing. Do we answer?':(ext&&ext.hungUpStage===0?'Call declined':ext&&ext.hungUp?'Hung up':'The call ended')+'. Who do we call to check?';
  const k=st?E.cases[current]:null,o=after&&ext&&ext.callbacks.length?k.callback.options.find(x=>x.id===ext.callbacks[ext.callbacks.length-1]):null;
  e.who.textContent=!k?'':after?(o&&line?o.title.en:''):k.caller.en;
  e.ask.textContent=phase==='incall'&&!panel&&!open('composer')?'No need to win the argument. Hang up':'';e.ask.hidden=!e.ask.textContent;
  const ring=phase==='incoming';e.vEn.red.textContent=ring?'Decline':'Hang up';e.vEn.yellow.textContent='Ask first';e.vEn.green.textContent=ring?'Answer':'Do as told';
  document.querySelectorAll('.vote-count').forEach(n=>{n.dataset.wide=n.textContent.trim().length>1?'1':'0';});
  if(k)document.querySelectorAll('.callback-option').forEach(btn=>{if(btn.dataset.en)return;const x=k.callback.options.find(y=>y.id===btn.dataset.option);if(x){btn.dataset.en='1';btn.querySelector('strong').textContent=x.title.en;}});
  // the stick: one sentence, one number. While it is out or just back, layouts D and F give it the room (not over a panel the judge has to answer)
  if(b.classList.contains('s-type')&&!$('reply').value&&(document.activeElement!==$('reply')||$('reply').disabled))b.classList.remove('s-type');   // the typed reply was sent
  const s=sChip(c);b.dataset.sevent=s.event&&!panel&&!(J.ui==='d'&&after)?'1':'0';b.dataset.spanel=panel?'1':'0';b.dataset.splain=s.plain?'1':'0';   // D after the hang-up: the large slot is the call's end, the status at the top right still says where the stick is
  if(e.head.textContent!==s.head)e.head.replaceChildren(...s.head.split(/(?<=\.) /).flatMap((t,i)=>{const x=jEl('span');x.textContent=t;return i?[' ',x]:[x];}));   // one sentence a line in layout D
  e.inl.textContent=s.inl||'';e.lab.textContent=s.fig?s.lab:'';e.fig.textContent=s.fig||'';e.fig.parentNode.hidden=!s.fig;e.note.textContent=s.note||'';e.note.hidden=!s.note;
  b.dataset.srejoin=J.rejoin?'1':'0';
  if(e.stat){const t=sStat(c);e.stat.dataset.k=t.k;e.stText.textContent=t.text;e.cpu.textContent=t.cpu;e.stat.setAttribute('aria-label','UGen300 '+t.say+', CPU '+t.cpu);
    e.pp.textContent=s.fig&&s.cpu?s.cpu:'';}
  if(e.job){const j=sJob(c),home=j.where==='chip'?e.slotChip:e.slotCpu;if(e.job.parentNode!==home)jFlip(e.job,home);
    e.job.dataset.live=j.live?'1':'0';e.job.dataset.where=j.where;e.job.firstElementChild.textContent=j.where==='off'?'Card counting is off':'Counting the cards';e.jobT.textContent=j.t!=null?jSec(j.t):'';
    e.plug.textContent=chip==='none'?'not connected':chip==='down'?({unplugged:'pulled out',restarting:'restarting',gaveup:'off for this call'}[c.why]||'not answering'):c.hot?'too hot':chip==='back'?'back':'plugged in';
    const pct=jPctNow(c);e.pct.textContent=pct!=null?Math.round(pct)+'% busy':'';}
  // the end of the call: what the room chose at the money ask, and who counted
  if(step==='done'){const v=ext&&ext.roomMoney,n=J.n,out=J.out;
    e.done.innerHTML=(v?'<span class="sd-vote"><b class="red">'+v.red+'</b><b class="yellow">'+v.yellow+'</b><b class="green">'+v.green+'</b><span>cards at the money ask</span></span>':'')
      +(n.chip+n.cpu?'<span class="sd-fact">The cards were counted '+n.chip+' times on the UGen300 and '+n.cpu+' on the CPU'+(out?'. Off the chip for '+jSec(out.recovS):'')+'</span>':'');}
  e.done.hidden=step!=='done';
  if(MOCK&&J.mock){const d=J.mock.d,ms=d&&d.states[J.mock.i];e.mock.hidden=false;
    e.mock.textContent=!d?'judge_mock.json is not served here':(ms.staged?'Staged, not measured: ':J.mock.cut?'Replay skipped, not timed: ':'Replay, not live: ')+ms.en;}
  // the operator's line. What the station itself is short of is said here, in the operator's language: the room has the status at the top right
  const n=JSTEPS.indexOf(step),warn=!J.ready?'讀取機台狀態':J.offline?'機台沒有回應':health.loading?'模型載入中，先等一下':!c.has?(health.llm?'這台沒接晶片，全部在 CPU':'規則模式，沒有載入模型'):c.hot?'晶片太熱，鏡頭先給 CPU':c.loading&&!J.rejoin?'晶片的鏡頭模型還在載入':'';
  e.hint.textContent=(warn?warn+'｜':'')+SHINT[jHostKey(step,c)]+(MOCK?'｜N 重播下一段':'');e.step.textContent=n<0?'':'第 '+(n+1)+'／'+JSTEPS.length+' 步';
  if(step==='standby')J.began=0;
  const sec=J.began?Math.floor((performance.now()-J.began)/1000):0;e.clock.textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0')+' / 3:00';e.clock.dataset.over=sec>=180?'1':'0';
  sFit($('conversation'));
}
function judgeStart(){if(jStep()!=='standby')return;consent=true;J.turn=J.last=null;J.n={chip:0,cpu:0};J.outs=0;J.out=null;J.owed=false;
  if(J.backAt&&!J.rejoin){J.backAt=0;J.backHow=null;['cs','load'].forEach(k=>{J[k].chip=J[k].chip.concat(J[k].back).slice(-JKEEP);J[k].back=[];});}
  startCall(J.call);J.began=performance.now();judgeRender();}   // nothing of the last call's return is said in this one
function judgeHome(){clearSession();J.began=0;J.turn=null;show('practice');}
// 12-05 (rehearsal): Edge restored 8 judge tabs; each polled the station and could ask for its own card count.
// The newest judge tab wins: an older one that hears it stops polling and says so.
function judgeOneTab(){
  if(typeof BroadcastChannel!=='function')return;
  const ch=new BroadcastChannel('robinsave-judge'),me=Math.random().toString(36).slice(2);
  ch.onmessage=ev=>{const m=ev.data||{};if(m.hello&&m.hello!==me&&!J.quiet){J.quiet=true;clearTimeout(J.pollTimer);
    const o=document.createElement('div');o.className='j-quiet';o.setAttribute('role','alert');
    o.style.cssText='position:fixed;inset:0;z-index:9999;background:#fff;color:#111;display:flex;align-items:center;justify-content:center;font:600 40px/1.3 system-ui,sans-serif;text-align:center;padding:40px';
    o.textContent='Another judge page is open. This one has stopped: close it.';document.body.append(o);}};
  ch.postMessage({hello:me});
}
function judgeInit(){
  judgeOneTab();
  J.ui=/^[a-f]$/.test(params.get('judgeui')||'')?params.get('judgeui'):'d';J.lite=/^[def]$/.test(J.ui);   // D is the stage layout; the others stay reachable
  if(E.cases[params.get('call')])J.call=params.get('call');
  document.documentElement.classList.add('judge-root');document.body.classList.add('judge','judge-'+J.ui);
  const root=$('practice'),e=J.el={};
  const cb=document.querySelector('.callback-only'),done=jEl('p','j-done');done.hidden=true;cb.append(done);e.done=done;e.vEn={};
  if(!J.lite){
  const top=jEl('header','j-top','<b>RobinSave 知更守護</b><span class="jt-call">這一通 <i>This call</i>：<b id="j-title"></b></span><span id="j-mock" class="jt-mock" hidden></span><span class="jt-sim">演練，不連網、不錄音 <i>Simulation, offline, nothing recorded</i></span>');
  const status=jEl('div','j-status','<p class="js-zh"><span id="js-zh"></span><span id="js-num" class="js-num"></span></p><p class="js-en" id="js-en"></p>');status.setAttribute('role','status');
  const band=jEl('div','j-band','<div class="jb-title" id="jb-title"></div><div class="jb-figs" id="jb-figs"></div>');band.hidden=true;band.setAttribute('role','status');
  const rail=jEl('aside','j-rail','<section class="jr-box" id="jr-chip"><header class="jr-bh"><i class="jr-stick"></i><b>UGen300</b><span class="jr-plug" id="jr-plug"></span></header><div class="jr-list" id="jr-chip-list"></div><p class="jr-empty" id="jr-empty" hidden></p></section>'
    +'<i class="jr-wire"></i><section class="jr-box" id="jr-cpu"><header class="jr-bh"><b>筆電 CPU</b><span class="jr-en">Host CPU</span><b class="jr-pct" id="jr-pct"></b><i class="jr-meter"><i id="jr-meter"></i></i><span class="jr-pct-note" id="jr-pct-note"></span></header><p class="jr-fixed" id="jr-fixed"></p><div class="jr-list" id="jr-cpu-list"></div></section><p class="jr-who" id="jr-who"></p>');
  rail.setAttribute('aria-label','UGen300');
  const standby=jEl('div','j-standby','<h1>先接一通假的 <span>Take a fake scam call first</span></h1><ol><li><b>一位評審拿話筒，用自己的話回他</b><span>One judge takes the handset and answers in their own words</span></li><li><b>其他評審舉紅、黃、綠牌，決定下一步</b><span>The other judges vote on each move with red, yellow and green cards</span></li><li><b>鏡頭數牌，UGen300 在算；中途請一位評審把它拔掉</b><span>The camera counts the cards on the UGen300. Midway a judge pulls it out</span></li></ol><button id="j-start" class="j-go">讓電話響 <span>Ring the phone</span></button>');
  const host=jEl('div','j-host','<span class="jh-step"><b>帶領人 <i>Host</i></b><span id="jh-step"></span></span><p><b id="jh-zh"></b><span id="jh-en"></span></p><span class="jh-clock" id="jh-clock"></span>');
  root.append(top,status,band,rail,standby,host,cb);
  Object.assign(e,{rail,title:$('j-title'),mock:$('j-mock'),sZh:$('js-zh'),sNum:$('js-num'),sEn:$('js-en'),band,bandT:$('jb-title'),bandF:$('jb-figs'),chip:$('jr-chip'),plug:$('jr-plug'),
    chipList:$('jr-chip-list'),cpuList:$('jr-cpu-list'),empty:$('jr-empty'),pct:$('jr-pct'),pctNote:$('jr-pct-note'),meter:$('jr-meter'),fixed:$('jr-fixed'),who:$('jr-who'),hostZh:$('jh-zh'),hostEn:$('jh-en'),hostStep:$('jh-step'),clock:$('jh-clock')});
  }
  [['red','hangup'],['yellow','ask'],['green','comply']].forEach(([c,v])=>{const i=jEl('i','jv-en');document.querySelector('[data-vote="'+v+'"]').append(i);e.vEn[c]=i;});
  // labels on this screen carry no symbols: plain words for the buttons the room can read
  [['rewind','倒帶重來','Rewind'],['stop','停止演練並清除','Stop practice & clear']].forEach(([id,zh,en])=>{$(id).setAttribute('data-zh',zh);$(id).setAttribute('data-en',en);});
  if(J.lite)stageInit(root,cb);
  // wrap the page's own functions: the call itself runs exactly as in group mode
  const show0=show,append0=append,facilitate0=facilitate,updateHud0=updateHud,updateHealth0=updateHealth,showRoom0=showRoom;
  showRoom=function(r){showRoom0(r);judgeRender();};   // a count just landed on the cards: the screen is redrawn with it
  show=function(){show0('practice');judgeRender();};
  append=function(kind,text,meta){const item=append0(kind,text,meta);
    if(J.lite){   // D, E, F: the caller's line carries its English, taken from the same authored line
      const en=(kind==='caller'||kind==='verifier')&&lang==='zh'?sEn(text):'';if(en){const p=jEl('p','s-en');p.textContent=en;item.append(p);item.classList.add('s-has-en');}
      judgeRender();return item;}
    item.querySelectorAll('.flag-chip').forEach((s,i)=>{s.textContent=s.textContent.replace(/^⚑ /,'');
      const f=J.ui==='c'&&lang==='zh'&&meta&&meta.flags&&E.FLAGS[meta.flags[i]];if(f){const en=document.createElement('i');en.textContent=f.en;s.append(en);}});
    item.querySelectorAll('.audio-play').forEach(b=>{b.textContent=tr('再聽一次','Replay');});judgeLines();return item;};
  // A reply that is spoken or typed while a vote is open moves the call on with the old count still on the cards: the page hides it and,
  // with it, stops the live count. The next vote (the money ask) must count again, so the prompt is drawn once more.
  facilitate=function(){facilitate0();if(!roomLive&&roomReady()&&phase==='incall'&&st&&(st.stage===2||st.stage===3))facilitate0();judgeRender();};
  updateHealth=function(){updateHealth0();judgeRender();};
  updateHud=function(stt,intent,label){updateHud0(stt,intent,label);
    if(stt)J.turn={stt};else if(label){J.turn=Object.assign(J.turn&&J.turn.stt&&!J.turn.label&&!J.turn.rules?J.turn:{},intent?{label:intent}:{rules:true});}judgeRender();};
  pollHealth=judgePoll;
  if(MOCK)judgeMock();
  judgeWatchFetch();
  if($('j-start'))$('j-start').onclick=judgeStart;
  document.querySelectorAll('[data-vote]').forEach(b=>b.addEventListener('click',()=>{if(phase==='incoming'||phase==='incall')J.turn={vote:true,count:J.last&&J.last.stage===jStage()&&performance.now()-J.last.at<JLIVE_MS*2?J.last:null};
    if(phase==='incoming')$('input-note').textContent='';},true));   // the ring vote is over: its "camera saw ..." line does not stay under the cards
  document.addEventListener('keydown',ev=>{
    if(ev.ctrlKey||ev.altKey||ev.metaKey||ev.repeat||document.querySelector('dialog[open]')||/^(INPUT|TEXTAREA)$/.test(ev.target.tagName||''))return;
    const k=ev.key.toLowerCase(),vote=v=>{const b=document.querySelector('[data-vote="'+v+'"]');if(b&&!b.disabled&&(phase==='incoming'||phase==='incall'))b.click();};
    const open=id=>!$(id).classList.contains('hidden'),pick=i=>{const b=document.querySelectorAll('.callback-option')[i];if(b&&!b.disabled)b.click();};
    if(k===' '&&jStep()==='standby'){ev.preventDefault();judgeStart();}
    else if(open('stopcheck-panel')){if(k==='y')$('stopcheck-yes').click();else if(k==='n')$('stopcheck-no').click();}
    else if(open('checkpoint-panel')){if(k==='y')$('checkpoint-yes').click();else if(k==='n')$('checkpoint-no').click();}   // "did you mean yes?": the judge's own answer
    else if(open('rewind-panel')){if(k==='r')$('rewind').click();}
    else if(phase==='callback'&&/^[123]$/.test(k))pick(Number(k)-1);   // who to call to check, left to right
    else if(k==='1')vote('hangup');else if(k==='2')vote('ask');else if(k==='3')vote('comply');
    else if(k==='m')recordVoice();else if(k==='h')hangUp();
    else if(k==='t'&&J.lite&&phase==='incall'&&!$('reply').disabled&&!$('composer').classList.contains('hidden')){ev.preventDefault();document.body.classList.add('s-type');$('reply').focus();}   // D, E, F: typing in place of the microphone
    else if(k==='r'&&(phase==='idle'||phase==='callback'||phase==='calling'))judgeHome();
    else if(k==='n'&&MOCK&&J.mock.d)J.mock.next();
  });
  setGroup(true);translate();show('practice');
  setInterval(judgeRender,1000);   // the clock, and "ran a moment ago" turning into "idle"
}
if(JUDGE)judgeInit();
pollHealth();

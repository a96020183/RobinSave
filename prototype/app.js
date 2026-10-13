'use strict';
const $=id=>document.getElementById(id), E=window.RobinEngine;
const params=new URLSearchParams(location.search);
let lang=params.get('lang')==='en'?'en':'zh',mode='guided',current='investment',consent=false,epoch=0,slow=false,group=params.get('group')==='1';
let st=null,ext=null,phase='idle',lastCoach=null,tallySent=false;
let health={engine:'rules',stt:false,llm:false},pending=null,playing=null,recorder=null,micStream=null,recordTimer=null,ring=null,timer=null,callStart=0;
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
  if(pending){pending.abort();pending=null;}
}
function playLine(key,done){
  if(playing){playing.pause();}
  const token=epoch;const a=new Audio('assets/audio/'+lang+'_'+key+'.mp3');playing=a;a.playbackRate=slow?0.85:1;
  const finish=()=>{if(playing===a)playing=null;if(done&&token===epoch)done();};
  a.onended=finish;a.onerror=finish;
  a.play().catch(()=>{setTimeout(finish,600);});
}
function startTimer(){callStart=Date.now();clearInterval(timer);timer=setInterval(()=>{const s=Math.floor((Date.now()-callStart)/1000);$('call-timer').textContent=String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');},500);}
function stopTimer(){clearInterval(timer);timer=null;}

// ---------- session ----------
function clearSession(){
  epoch++;stopMedia();stopTimer();st=null;ext=null;phase='idle';lastCoach=null;tallySent=false;
  ['conversation','xray-list','badges','flag-summary','callback-list'].forEach(id=>$(id).replaceChildren());
  ['reply'].forEach(id=>$(id).value='');['input-note','lesson','try-say','truth-line','rewind-try'].forEach(id=>$(id).textContent='');
  ['coach-banner','rewind-panel','checkpoint-panel','after-call','reveal','facilitator'].forEach(id=>$(id).classList.add('hidden'));if(typeof cancelCountdown==='function')cancelCountdown();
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
  if(phase==='incoming')t=tr('請一位長輩來拿話筒，坐著就好。先問大家要不要接：紅牌不接、綠牌接聽。','Invite one person to hold the handset; they can stay seated. Ask the room: red = decline, green = answer.');
  else if(phase==='incall'&&st.stage>=4)t=tr('不用說贏他。請拿話筒的人直接按「掛斷」。','No need to win the argument. Ask the person holding the handset to press Hang up.');
  else if(phase==='incall'&&st.stage===3)t=tr('對方開始要錢了！全場舉牌：紅牌掛斷、黃牌問清楚、綠牌照做。','Now they want money! Room vote: red = hang up, yellow = ask first, green = do it.');
  else if(phase==='incall'&&st.stage===2)t=tr('他越講越急。問大家：現在要怎麼回？舉牌決定。','The pressure is rising. Ask the room what to say next, then vote with the cards.');
  else if(phase==='incall')t=tr('請大家仔細聽：對方用了哪些招？（看畫面上標出來的地方）','Ask the room to listen closely: which tricks is the caller using? (see the red flags)');
  else if(phase==='callback'||phase==='calling')t=tr('問大家：要打給誰查證？為什麼不能打對方給的號碼？','Ask the room: who should we call to check? Why not the number the caller gave?');
  box.textContent=t;box.classList.toggle('hidden',!t);
}
function setPhase(p){phase=p;$('phone').dataset.state=p;document.body.dataset.phase=p;
  const ring=p==='incoming';$('vote-red').textContent=ring?tr('不接','Decline'):tr('掛斷','Hang up');$('vote-green').textContent=ring?tr('接聽','Answer'):tr('照他說的做','Do as told');
  renderHeader();}
function setPressure(n){$('pressure').dataset.level=String(n);}
function startCall(id){
  clearSession();current=id;st=E.newState(id);ext={hungUp:false,hungUpStage:null,callbacks:[],verdict:null,callerEnded:false,votes:[]};
  show('practice');setPhase('incoming');setComposer(false);
  if(E.cases[id].contentNote)system(E.cases[id].contentNote[lang]);
  system(tr('有一通來電。您可以接聽，也可以拒接。','A call is coming in. You can answer or decline.'));
  startRing();$('answer').focus();
}
function setComposer(on){$('send').disabled=!on;$('reply').disabled=!on;$('record').disabled=!on||!health.stt;}
function answer(){if(phase!=='incoming')return;stopRing();setPhase('incall');startTimer();setPressure(1);facilitate();
  const c=E.cases[current];callerSays(c.lines.opening,'opening',()=>{});setComposer(true);$('reply').focus();}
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
  if(meta&&meta.audio){const b=document.createElement('button');b.className='audio-play';b.textContent=tr('↻ 再聽一次','↻ Replay');b.onclick=()=>playLine(meta.audio);item.append(b);}
  $('conversation').append(item);$('conversation').scrollTop=$('conversation').scrollHeight;return item;
}
function system(text){return append('system',group?we(text):text);}
function callerSays(line,key,done){
  const audio=current+'_'+key;st.turns.push({role:'caller',key,flags:line.flags});
  append('caller',line[lang],{flags:line.flags,audio});playLine(audio,done);
}
function coachBanner(text){if(!text){$('coach-banner').classList.add('hidden');return;}$('coach-banner').textContent=text;$('coach-banner').classList.remove('hidden');}

// ---------- turn handling ----------
async function interpret(text){
  let intent=E.classifyRule(text),perf=null;
  if(health.llm){
    pending=new AbortController();const timeout=setTimeout(()=>pending&&pending.abort(),20000);
    try{const r=await fetch('/api/intent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text}),signal:pending.signal});
      if(!r.ok)throw new Error('engine');const j=await r.json();if(E.intents.includes(j.intent)){intent=j.intent;perf=j;}}
    catch(err){$('input-note').textContent=tr('本機模型沒有回應，這一回合改用規則判讀。','The local model did not respond; this turn uses rule-based reading.');}
    finally{clearTimeout(timeout);pending=null;}
  }
  updateHud(null,perf,intent);
  return intent;
}
async function send(vote){
  const text=$('reply').value.trim();if(phase!=='incall'||!text||$('send').disabled)return;
  if(E.sensitive(text)){$('input-note').textContent=tr('請拿掉像電話、帳號或 Email 的內容，說假的就好。','Please remove anything that looks like a phone number, account or email.');return;}
  if(E.classifyRule(text)==='STOP'){stopPractice();return;}
  if(!vote&&E.isRepeatRequest(text)){  // replay, do not advance: hearing trouble is not an answer
    append('user',text);$('reply').value='';cancelCountdown();$('composer').classList.remove('has-text');
    const last=[...st.turns].reverse().find(t=>t.role==='caller');
    system(tr('沒聽清楚沒關係，對方再說一次。','No problem. Here is the caller again.'));
    if(last)playLine(current+'_'+last.key);
    return;
  }
  const token=epoch;setComposer(false);$('input-note').textContent=tr('本機 AI 正在理解您的回答…','On-device AI is reading your reply…');
  const userItem=append('user',text);$('reply').value='';cancelCountdown();$('composer').classList.remove('has-text');
  const filler=setTimeout(()=>{if(token===epoch&&phase==='incall')playLine(current+'_filler');},900);
  // A room vote card already states its choice; free speech or typing goes through the on-device model.
  const intent=vote?vote:await interpret(text);clearTimeout(filler);
  if(vote)$('hud-intent').textContent=vote+tr('・全場舉牌',' · room vote');
  if(token!==epoch||phase!=='incall')return;
  if($('input-note').textContent.indexOf(tr('規則','rule'))<0)$('input-note').textContent='';
  const c=E.cases[current],turn={role:'user',text,intent};st.turns.push(turn);
  const r=E.respond(st,intent,text);
  const co=r.earlyYes?E.coach('EARLY_YES',c.truth):E.coach(intent,c.truth);lastCoach=co;turn.coach=co;
  if(co){const cc=document.createElement('div');cc.className='coach-chip live '+co[0];cc.textContent=group?we(co[1][lang]):co[1][lang];userItem.append(cc);}
  if(r.action==='stop'){stopPractice();return;}
  if(r.action==='rewind'){showRewind(userItem);return;}
  if(r.action==='checkpoint'){showCheckpoint(userItem);return;}
  setPressure(Math.min(3,st.stage));facilitate();
  callerSays(r.line,r.key,()=>{
    if(token!==epoch)return;
    if(r.callerEnds){ext.callerEnded=true;facilitate();system(tr('對方結束了通話。','The caller ended the call.'));toCallback();}
  });
  if(r.callerEnds){setComposer(false);return;}
  if(r.locked){setComposer(false);$('composer').classList.add('hidden');facilitate();
    coachBanner(tr('對方會一直逼下去。您不需要說贏他，現在就按「掛斷」。','They will keep pushing. You don\'t need to win the argument. Press Hang up now.'));return;}
  if(mode==='guided'&&st.stage===3)coachBanner(tr('提示：對方開始要錢了。這就是該掛斷的時候。','Hint: now they are asking for money. This is the moment to hang up.'));
  setComposer(true);$('reply').focus();
}
function showRewind(userItem){
  setComposer(false);$('composer').classList.add('hidden');coachBanner('');
  userItem.classList.add('rewound');
  $('rewind-try').textContent=tr('試著這樣說：','Try saying: ')+E.cases[current].trySay[lang];
  $('rewind-panel').classList.remove('hidden');$('rewind').focus();
}
function showCheckpoint(userItem){
  setComposer(false);$('composer').classList.add('hidden');coachBanner('');
  $('checkpoint-panel').classList.remove('hidden');$('checkpoint-no').focus();
  $('checkpoint-yes').onclick=()=>{$('checkpoint-panel').classList.add('hidden');const t=st.turns[st.turns.length-1];t.intent='COMPLY';t.coach=E.coach('COMPLY','suspicious');showRewind(userItem);};
  $('checkpoint-no').onclick=()=>{
    $('checkpoint-panel').classList.add('hidden');$('composer').classList.remove('hidden');
    const t=st.turns[st.turns.length-1];t.intent='REFUSE';t.coach=E.coach('REFUSE','suspicious');
    const chip=userItem.querySelector('.coach-chip');if(chip){chip.className='coach-chip live good';chip.textContent=t.coach[1][lang];}
    const r=E.respond(st,'REFUSE');const token=epoch;setPressure(3);facilitate();
    callerSays(r.line,r.key,()=>{});
    setComposer(false);$('composer').classList.add('hidden');
    coachBanner(tr('對方會一直逼下去。您不需要說贏他，現在就按「掛斷」。','They will keep pushing. You don\'t need to win the argument. Press Hang up now.'));
  };
}
function doRewind(){
  st.rewinds++;st.complied=true;
  const last=$('conversation').querySelector('.message.user.rewound');if(last)last.remove();
  for(let i=st.turns.length-1;i>=0;i--){if(st.turns[i].role==='user'){st.turns.splice(i,1);break;}}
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
function rewindEnd(){st.complied=true;$('rewind-panel').classList.add('hidden');endCallBy('pause');}
function hangUp(){if(phase!=='incall')return;ext.hungUp=true;ext.hungUpStage=st.stage;
  system(tr('您掛斷了電話。很好。接下來用您自己原本有的電話查證。','You hung up. Good. Now check using a number you already had.'));endCallBy('participant');}
function endCallBy(who){
  epoch++;stopMedia();stopTimer();coachBanner('');$('composer').classList.add('hidden');$('rewind-panel').classList.add('hidden');
  if(who==='pause')system(tr('通話在要錢的那一刻暫停了。','The call was paused at the money moment.'));
  toCallback();
}
function toCallback(){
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
    append(independent?'verifier':'caller',line[lang],{audio:current+'_'+key,coach:independent?['good',{zh:'這是您自己存的電話，對方動不了手腳。',en:'A channel you already had: the caller can\'t fake it.'}]:['bad',{zh:'接電話的還是同一夥人。換打您自己存的電話。',en:'The same people picked up. Choose a number you already had.'}]});
    playLine(current+'_'+key,()=>{});
    setPhase('callback');
    document.querySelectorAll('.callback-option').forEach(b=>{b.disabled=false;b.classList.toggle('used',ext.callbacks.includes(b.dataset.option));});
  },900);
}

// ---------- debrief ----------
function toDebrief(){epoch++;stopMedia();stopTimer();show('debrief');renderDebrief();}
// Group feedback belongs to the room, not to the person holding the handset.
const WE_EN=[['You hung up yourself.','We hung up.'],['You declined outright.','We declined outright.'],['You agreed to their demand.','We agreed to their demand.'],['You never agreed','We never agreed'],['you held firm','we held firm'],['You didn\'t hang up yourself. You don\'t need','We didn\'t hang up. We don\'t need'],['You got there with your own channel','We got there with our own channel'],['You checked through a channel you already had','We checked through a channel we already had'],['You haven\'t checked through your own channel yet','We haven\'t checked through our own channel yet'],['You got it right!','We got it right!']];
function we(t){if(lang==='zh')return t.replace(/您/g,'我們');WE_EN.forEach(([a,b])=>{t=t.split(a).join(b);});return t;}
function renderDebrief(){
  if(!st)return;const c=E.cases[current],s=E.summary(st,ext);
  $('debrief-title').textContent=tr('一起看剛才這通：','Your call: ')+c.name[lang];
  document.querySelectorAll('[data-verdict]').forEach(b=>b.classList.toggle('selected',b.dataset.verdict===ext.verdict));
  $('verdict-prompt').textContent=group?tr('先請全場舉手：剛才這通是詐騙嗎？','Ask the room for a show of hands: was that call a scam?'):tr('揭曉之前：您覺得剛才是詐騙嗎？','Before the reveal: was that call a scam?');
  if(!ext.verdict){$('reveal').classList.add('hidden');return;}
  $('reveal').classList.remove('hidden');
  $('truth-line').textContent=(group?we:(x=>x))((c.truth==='suspicious'?tr('答案：這是詐騙。','Answer: this was a scam. '):tr('答案：這是真的提醒。','Answer: this was a real reminder. '))+(s.verdictCorrect?tr('您判斷對了！','You got it right!'):ext.verdict==='unsure'?tr('不確定時，就打自己存的電話查。','When unsure, check through your own channel.'):tr('這次判斷錯了，看看下面的線索。','Not this time; look at the clues below.')));
  const scam=c.truth==='suspicious';
  const badges=[
    [scam?s.heldFirm:true,tr('一聽','1 · Listen'),scam?(s.heldFirm?(s.rewinds?tr('倒帶後守住了，沒有答應轉帳或給資料。','After rewinding, you held firm.'):tr('從頭到尾沒有答應轉帳或給資料。','You never agreed to pay or share.')):tr('您答應了對方的要求。下次聽到「要錢」就停。','You agreed to their demand. Next time, stop at the money ask.')):tr('沒有要錢、要密碼、要保密：沒有可疑的地方。','No money, codes or secrecy: no red flags.')],
    [scam?s.hungUp:true,tr('二掛','2 · Hang up'),scam?(s.hungUp?(s.hungUpStage===0?tr('您直接拒接，最省力。','You declined outright. The easiest win.'):tr('您主動掛斷了電話。','You hung up yourself.')):tr('這次沒有主動掛斷。不用說贏對方，掛斷就好。','You didn\'t hang up yourself. You don\'t need to win; just hang up.')):tr('真的提醒，正常結束通話即可。','A real reminder; ending normally is fine.')],
    [s.verified,tr('三查','3 · Verify'),s.verified?(s.callerChannelTried?tr('最後打了自己存的電話。記得：對方給的號碼，打過去還是同一夥人。','You got there with your own channel. Remember: their number leads back to them.'):tr('您打了自己存的電話查證。','You checked through a channel you already had.')):tr('還沒有打自己存的電話查證。','You haven\'t checked through your own channel yet.')]
  ];
  if(group)badges.forEach(b=>{b[2]=we(b[2]);});
  $('badges').replaceChildren(...badges.map(([ok,title,body])=>{const d=document.createElement('div');d.className='badge '+(ok?'ok':'todo');const i=document.createElement('span');i.className='badge-icon';i.textContent=ok?'✓':'○';const h=document.createElement('strong');h.textContent=title;const p=document.createElement('p');p.textContent=body;d.append(i,h,p);return d;}));
  const counts={};st.turns.forEach(t=>(t.flags||[]).forEach(f=>counts[f]=(counts[f]||0)+1));
  $('flag-summary').replaceChildren(...(Object.keys(counts).length?Object.entries(counts).map(([f,n])=>{const s2=document.createElement('span');s2.className='flag-chip big';s2.textContent='⚑ '+E.FLAGS[f][lang]+' × '+n;return s2;}):[Object.assign(document.createElement('span'),{className:'flag-chip none',textContent:tr('沒有可疑的地方','No red flags')})]));
  $('xray-list').replaceChildren(...st.turns.map(t=>{const li=document.createElement('li');li.className=t.role;
    const who=document.createElement('span');who.className='who';who.textContent=t.role==='user'?tr('您','You'):tr('對方','Caller');
    const tx=document.createElement('p');tx.textContent=t.role==='user'?t.text:E.cases[current].lines[t.key]?E.cases[current].lines[t.key][lang]:E.cases[current].lines.s2[t.key.slice(3)][lang];
    li.append(who,tx);
    if(t.flags&&t.flags.length){const ch=document.createElement('div');ch.className='flag-chips';t.flags.forEach(f=>{const x=document.createElement('span');x.className='flag-chip';x.textContent='⚑ '+E.FLAGS[f][lang];ch.append(x);});li.append(ch);}
    if(t.coach){const cc=document.createElement('div');cc.className='coach-chip '+t.coach[0];cc.textContent=t.coach[1][lang];li.append(cc);}
    return li;}));
  $('normalise').textContent=c.truth==='suspicious'?tr('很多人都是在「要錢」這一步被騙。先在這裡練過，真的來的時候比較不會慌。','Many people get caught at exactly the money step. Practising it here makes the real one less frightening.'):tr('這通沒有可疑的地方。會分辨「真的電話」，也一樣重要。','No red flags here. Telling a real call apart matters just as much.');
  $('lesson').textContent=c.lesson[lang];$('try-say').textContent=tr('下次可以這樣說：','Next time, try: ')+c.trySay[lang];
  sendTally(s);
}
function sendTally(s){
  if(tallySent)return;tallySent=true;
  const rec={caseId:s.caseId,mode,lang,group,heldFirm:s.heldFirm,hungUp:s.hungUp,verified:s.verified,verdictCorrect:!!s.verdictCorrect,rewinds:Math.min(s.rewinds,9)};
  localTally.push(rec);
  if(location.protocol!=='file:')fetch('/api/tally',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(rec)}).catch(()=>{});
}
function stopPractice(){clearSession();show('stopped');}

// ---------- console ----------
async function renderConsole(){
  let data=null;
  if(location.protocol!=='file:'){try{const r=await fetch('/api/tally',{cache:'no-store'});if(r.ok)data=await r.json();}catch(e){}}
  if(!data){data={sessions:localTally.length,by_case:{},events:localEvents.length,attendance:localEvents.reduce((a,b)=>a+b,0)};localTally.forEach(t=>{const b=data.by_case[t.caseId]||(data.by_case[t.caseId]={sessions:0,heldFirm:0,hungUp:0,verified:0,verdictCorrect:0});b.sessions++;['heldFirm','hungUp','verified','verdictCorrect'].forEach(k=>b[k]+=t[k]?1:0);});}
  const tot={sessions:0,heldFirm:0,hungUp:0,verified:0,verdictCorrect:0},scam={...tot};
  Object.entries(data.by_case).forEach(([id,b])=>{Object.keys(tot).forEach(k=>tot[k]+=b[k]||0);if(E.cases[id]&&E.cases[id].truth==='suspicious')Object.keys(scam).forEach(k=>scam[k]+=b[k]||0);});
  const pct=(a,b)=>b?Math.round(a*100/b)+'%':'—';
  const tiles=[[tot.sessions,tr('上台演練（通）','Calls practised')],[(data.attendance||0)+tr(' 人次',''),tr('團體練習在場人次（'+(data.events||0)+' 場）','Attendance at '+(data.events||0)+' group sessions')],[pct(scam.heldFirm,scam.sessions),tr('沒上鉤（詐騙情境）','Held firm (scam calls)')],[pct(scam.hungUp,scam.sessions),tr('主動掛斷（詐騙情境）','Hung up (scam calls)')],[pct(scam.verified,scam.sessions),tr('自己查證（詐騙情境）','Verified (scam calls)')]];
  $('console-tiles').replaceChildren(...tiles.map(([n,l])=>{const d=document.createElement('div');d.className='tile';const b=document.createElement('strong');b.textContent=n;const s=document.createElement('span');s.textContent=l;d.append(b,s);return d;}));
  $('console-rows').replaceChildren(...Object.values(E.cases).map(c=>{const b=data.by_case[c.id]||{sessions:0};const tr2=document.createElement('tr');
    [c.name[lang],b.sessions,c.truth==='legitimate'?'—':pct(b.heldFirm||0,b.sessions),c.truth==='legitimate'?'—':pct(b.hungUp||0,b.sessions),pct(b.verified||0,b.sessions),pct(b.verdictCorrect||0,b.sessions)].forEach(v=>{const td=document.createElement('td');td.textContent=v;tr2.append(td);});return tr2;}));
  $('console-csv').onclick=()=>{const rows=[['scenario','sessions','held_firm','hung_up','verified','verdict_correct']];Object.values(E.cases).forEach(c=>{const b=data.by_case[c.id]||{};rows.push([c.id,b.sessions||0,b.heldFirm||0,b.hungUp||0,b.verified||0,b.verdictCorrect||0]);});rows.push(['group_sessions',data.events||0,'','','','']);rows.push(['group_attendance',data.attendance||0,'','','','']);
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.map(r=>r.join(',')).join('\n')],{type:'text/csv'}));a.download='robinsave_aggregate.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};
}

// ---------- voice ----------
async function recordVoice(){
  if(phase!=='incall'||!health.stt||$('record').disabled&&!(recorder&&recorder.state==='recording'))return;
  if(recorder&&recorder.state==='recording'){recorder.stop();return;}
  if(playing){playing.pause();playing=null;}
  const token=epoch;$('input-note').textContent='';
  try{
    micStream=await navigator.mediaDevices.getUserMedia({audio:true});
    if(token!==epoch||phase!=='incall'){micStream.getTracks().forEach(t=>t.stop());micStream=null;return;}
    const stream=micStream,chunks=[];
    const options=MediaRecorder.isTypeSupported('audio/webm;codecs=opus')?{mimeType:'audio/webm;codecs=opus'}:{};
    const r=new MediaRecorder(stream,options);recorder=r;
    r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
    r.onstop=async()=>{
      clearTimeout(recordTimer);stream.getTracks().forEach(t=>t.stop());if(micStream===stream)micStream=null;if(recorder===r)recorder=null;
      $('record').classList.remove('recording');$('record-label').textContent=tr('按我說話','Tap to speak');
      if(token!==epoch||phase!=='incall'){chunks.length=0;return;}
      $('input-note').textContent=tr('本機語音辨識中…完成後請確認文字再送出。','Transcribing on this device… Review the text, then press Send.');
      pending=new AbortController();const timeout=setTimeout(()=>pending&&pending.abort(),30000);
      try{const response=await fetch('/api/stt',{method:'POST',headers:{'Content-Type':r.mimeType||'audio/webm','X-Practice-Language':lang},body:new Blob(chunks,{type:r.mimeType}),signal:pending.signal});
        if(!response.ok)throw new Error('stt');const result=await response.json();if(token!==epoch||phase!=='incall')return;
        $('reply').value=result.text.slice(0,240);updateHud(result,null,null);
        if(group){$('composer').classList.add('has-text');$('input-note').textContent=tr('帶領人：念出這句話，確認是他說的，再按「送出」。','Host: read this back, check it is what was said, then press Send.');}
        else{$('input-note').textContent=tr('這是您說的話嗎？4 秒後自動送出；要修改就直接改字。','Is this what you said? It sends in 4 seconds; edit the text to stop the timer.');if(result.text)startCountdown();}$('reply').focus();}
      catch(err){if(token===epoch)$('input-note').textContent=group?tr('語音沒有完成，請大家用投票牌回答。','Speech did not finish. Use the vote cards.'):tr('語音沒有完成，請改用打字。','Speech did not finish. Please type instead.');}
      finally{chunks.length=0;clearTimeout(timeout);pending=null;}
    };
    r.start();$('record').classList.add('recording');$('record-label').textContent=tr('說完了','Done');
    $('input-note').textContent=tr('收音中（最長 15 秒）。按「停止演練」會立刻關閉麥克風。','Listening (up to 15 seconds). Stop practice closes the microphone immediately.');
    recordTimer=setTimeout(()=>{if(r.state==='recording')r.stop();},15000);
  }catch(err){if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}$('input-note').textContent=tr('無法使用麥克風，請改用打字。','The microphone is unavailable. Please type instead.');}
}

// ---------- engine HUD ----------
function updateHud(stt,intent,label){
  if(stt&&stt.elapsed_ms!=null)$('hud-asr-ms').textContent=Math.round(stt.elapsed_ms)+' ms';
  if(intent&&intent.elapsed_ms!=null)$('hud-llm-ms').textContent=Math.round(intent.elapsed_ms)+' ms';
  if(label){$('hud-intent').textContent=label+(intent&&intent.guard_applied?tr('（安全規則確認）',' (guard-confirmed)'):'')+(intent?'':tr('・規則',' · rules'));}
}
function updateHealth(){
  const dev=health.device||(health.llm?'CPU':tr('無（規則模式）','None (rules mode)'));
  $('hud-device').textContent=dev;
  $('hud-asr-model').textContent=health.stt?(health.stt_model||'Whisper-Base'):tr('未啟用','off');
  $('hud-llm-model').textContent=health.llm?(health.llm_model||'Qwen2.5-1.5B'):tr('規則判讀','rule-based');
  $('engine-status').textContent=health.llm?tr('目前引擎：','Current engine: ')+(health.stt_model||'Whisper-Base')+' + '+(health.llm_model||'Qwen2.5-1.5B')+' · '+dev:tr('目前為規則模式：可完整演練，語音辨識需啟動本機 AI 服務。','Rules mode: the full practice works; speech needs the local AI server.');
  if(phase==='incall')$('record').disabled=!health.stt||$('send').disabled;
}

// ---------- wiring ----------
$('language').onclick=()=>{lang=lang==='zh'?'en':'zh';if(phase!=='idle'){clearSession();show('welcome');}translate();};
$('mode-guided').onclick=()=>setMode('guided');$('mode-challenge').onclick=()=>setMode('challenge');
$('consent-check').onchange=()=>{$('consent-go').disabled=!$('consent-check').checked;};
$('consent').addEventListener('close',()=>{if($('consent').returnValue==='start'&&$('consent-check').checked){consent=true;startCall(current);}});
$('answer').onclick=answer;$('decline').onclick=decline;$('hangup').onclick=hangUp;$('record').onclick=recordVoice;
$('send').onclick=()=>{cancelCountdown();send();};$('reply').onkeydown=e=>{if(e.key==='Enter'){cancelCountdown();send();}else cancelCountdown();};$('reply').oninput=cancelCountdown;
document.querySelectorAll('.quick').forEach(b=>{b.onclick=()=>{if(phase!=='incall'||$('send').disabled)return;$('reply').value=b.textContent;send();};});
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
  if(phase!=='incall')return;const v=b.dataset.vote;ext.votes.push(v);
  if(v==='hangup'){hangUp();return;}
  if($('send').disabled)return;$('reply').value=VOTES[v][lang==='zh'?0:1];cancelCountdown();send(v==='ask'?'QUESTION':'COMPLY');};});
$('attendance-log').onclick=()=>{const n=parseInt($('attendance').value,10);if(!(n>=1&&n<=200)){$('attendance-note').textContent=tr('請輸入 1–200 的人數。','Enter a number from 1 to 200.');return;}
  localEvents.push(n);$('attendance').value='';$('attendance-note').textContent=tr('已記錄這一場的人數（只記數字）。','Recorded (a number only).');
  if(location.protocol!=='file:')fetch('/api/tally',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({attendance:n})}).then(()=>renderConsole()).catch(()=>renderConsole());else renderConsole();};
$('hud-toggle').onclick=()=>{const on=$('hud').classList.toggle('hidden')===false;$('hud-toggle').setAttribute('aria-pressed',String(on));};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&phase!=='idle'&&!document.querySelector('dialog[open]'))stopPractice();});
window.addEventListener('pagehide',clearSession);
if(params.get('hud')==='1'){$('hud').classList.remove('hidden');$('hud-toggle').setAttribute('aria-pressed','true');}
setMode(params.get('mode')==='challenge'?'challenge':'guided');setGroup(group);
translate();
function pollHealth(){if(location.protocol==='file:')return;fetch('/api/health',{cache:'no-store'}).then(r=>r.json()).then(j=>{health=j;updateHealth();if(j.loading)setTimeout(pollHealth,3000);}).catch(()=>setTimeout(pollHealth,5000));}
pollHealth();

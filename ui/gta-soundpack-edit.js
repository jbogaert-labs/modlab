// Page "Geluidspakket maken" (gta-soundpack-edit.html): one pack as a draft, see plugins/gta_soundpack_draft.py.
I18N.add({
 title:{nl:'Geluidspakket maken',en:'Make a sound pack'},sub:{nl:'San Andreas: nieuwe geluiden verzamelen, beluisteren en dan pas toepassen.',en:'San Andreas: collect new sounds, listen to them, and only then apply.'},
 toInv:{nl:'Overzicht van alle geluiden',en:'Overview of all sounds'},toAudio:{nl:'GTA Geluid',en:'GTA Sound'},
 what:{nl:'Een pakket is een concept: er verandert niets in GTA Geluid of in de game tot je op Toepassen drukt. Installeren in de game doe je daarna in GTA Geluid, met back-up.',en:'A pack is a draft: nothing changes in GTA Sound or in the game until you press Apply. You then install it into the game in GTA Sound, with a backup.'},
 pack:{nl:'Pakket',en:'Pack'},newName:{nl:'Naam',en:'Name'},make:{nl:'Nieuw pakket',en:'New pack'},rename:{nl:'Naam wijzigen',en:'Rename'},del:{nl:'Verwijderen',en:'Delete'},
 noPack:{nl:'Nog geen pakket. Geef een naam en klik op Nieuw pakket.',en:'No pack yet. Enter a name and click New pack.'},confirmDel:{nl:'Pakket "{n}" met alle bestanden erin verwijderen? Wat al is toegepast blijft staan.',en:'Delete pack "{n}" with all files in it? What was already applied stays.'},
 stop:{nl:'Stoppen',en:'Stop'},stopping:{nl:'Stopt…',en:'Stopping…'},
 hFiles:{nl:'1. Bestanden',en:'1. Files'},upload:{nl:'Uploaden',en:'Upload'},uploading:{nl:'Bezig met uploaden en controleren…',en:'Uploading and checking…'},
 filesNote:{nl:'Meerdere bestanden of een zip: wav, mp3, flac, ogg, m4a. Hoogstens 100 MB per bestand; van een los geluid telt de eerste twee minuten.',en:'Several files or a zip: wav, mp3, flac, ogg, m4a. At most 100 MB per file; for a loose sound the first two minutes count.'},
 upOk:{nl:'{n} bestanden toegevoegd.',en:'{n} files added.'},upBad:{nl:'Niet toegevoegd:',en:'Not added:'},nFiles:{nl:'{n} bestanden in dit pakket ({u} gebruikt, {b})',en:'{n} files in this pack ({u} in use, {b})'},
 used:{nl:'gebruikt',en:'in use'},listen:{nl:'▶ laden',en:'▶ load'},remove:{nl:'weghalen',en:'remove'},
 hLoose:{nl:'2. Losse geluiden',en:'2. Loose sounds'},looseNote:{nl:'Koppel bestanden aan geluiden van de game. ModLab doet een voorstel op bestandsnaam; jij kijkt het na. Stilte vooraan gaat weg, de aanslag blijft op zijn plaats, een loop wordt naadloos en het volume volgt het origineel.',en:'Link files to sounds of the game. ModLab suggests a link by file name; you check it. Leading silence goes, the attack stays in place, a loop becomes seamless and the volume follows the original.'},
 group:{nl:'Groep',en:'Group'},suggest:{nl:'Voorstel maken',en:'Suggest links'},noFree:{nl:'Alle bestanden zijn al gekoppeld. Upload er eerst nieuwe.',en:'All files are linked already. Upload new ones first.'},
 file:{nl:'Bestand',en:'File'},toSound:{nl:'Geluid in de game',en:'Sound in the game'},right:{nl:'Rechterkant',en:'Right side'},none:{nl:'(geen)',en:'(none)'},choose:{nl:'(niet koppelen)',en:'(do not link)'},
 link:{nl:'Koppelen ({n})',en:'Link ({n})'},hide:{nl:'Sluiten',en:'Close'},hasRight:{nl:'met {f} als rechterkant',en:'with {f} as the right side'},inPack:{nl:'al in dit pakket',en:'already in this pack'},isRepl:{nl:'al vervangen in GTA Geluid',en:'already replaced in GTA Sound'},
 sound:{nl:'Geluid',en:'Sound'},orig:{nl:'Origineel',en:'Original'},neu:{nl:'Nieuw',en:'New'},settings:{nl:'Bijstellen',en:'Adjust'},start:{nl:'Begin (s)',en:'Start (s)'},end:{nl:'Einde (s, 0 = alles)',en:'End (s, 0 = all)'},
 gain:{nl:'Volume (dB)',en:'Volume (dB)'},xf:{nl:'Overgang (ms)',en:'Crossfade (ms)'},save:{nl:'Opnieuw maken',en:'Make again'},groupGain:{nl:'Volume van deze groep (dB)',en:'Volume of this group (dB)'},set:{nl:'Instellen',en:'Set'},
 loop:{nl:'loop',en:'loop'},once:{nl:'eenmalig',en:'once'},left1:{nl:'links',en:'left'},right1:{nl:'rechts',en:'right'},lack:{nl:'{n} dB zachter dan het origineel: harder kan niet zonder vervorming',en:'{n} dB quieter than the original: louder is not possible without distortion'},
 todo:{nl:'nog niet bewerkt',en:'not processed yet'},retry:{nl:'Verder met de rest',en:'Continue with the rest'},nSounds:{nl:'{n} koppelingen',en:'{n} links'},
 hEng:{nl:'3. Motoren',en:'3. Engines'},engNote:{nl:'Zet meer banken in de rij; ze worden na elkaar gevuld, elk met een eigen auto en klank. Met een autonaam zoekt ModLab zelf opnames op YouTube. Die zijn alleen voor eigen gebruik.',en:'Queue several banks; they are filled one after another, each with its own car and tone. With a car name ModLab looks for recordings on YouTube. Those are for private use only.'},
 bank:{nl:'Motorbank',en:'Engine bank'},source:{nl:'Bron',en:'Source'},byName:{nl:'YouTube, op naam van de auto',en:'YouTube, by car name'},car:{nl:'Echte auto',en:'Real car'},cyl:{nl:'Cilinders',en:'Cylinders'},type:{nl:'Motortype',en:'Engine type'},
 petrol:{nl:'benzine',en:'petrol'},diesel:{nl:'diesel',en:'diesel'},highrev:{nl:'hoogtoerig',en:'high-revving'},both:{nl:'ook de andere bank van dit paar',en:'the other bank of this pair too'},
 tone:{nl:'Klank',en:'Tone'},bass:{nl:'Bas erbij (dB)',en:'More bass (dB)'},tame:{nl:'Zoemtonen dempen (dB)',en:'Tame humming tones (dB)'},quiet:{nl:'Stationair en gas los harder (dB)',en:'Idle and lift-off louder (dB)'},crackle:{nl:'Knetteren (0 tot 1)',en:'Crackle (0 to 1)'},semi:{nl:'Halve tonen',en:'Semitones'},
 addQ:{nl:'In de rij zetten',en:'Add to queue'},fill:{nl:'Banken vullen ({n})',en:'Fill banks ({n})'},needCar:{nl:'Vul de naam van de echte auto in of kies een opname.',en:'Enter the name of the real car or choose a recording.'},
 demo:{nl:'Voorbeeld: toerental op en neer',en:'Example: rpm up and down'},demoNote:{nl:'Dit voorbeeld is een benadering. Hoe de game de geluiden precies mengt is niet bekend.',en:'This example is an approximation. How the game mixes the sounds exactly is not known.'},
 s_ok:{nl:'klaar',en:'ready'},s_error:{nl:'mislukt',en:'failed'},s_queued:{nl:'in de rij',en:'queued'},s_running:{nl:'bezig',en:'running'},s_stopped:{nl:'gestopt',en:'stopped'},again:{nl:'Opnieuw',en:'Again'},from:{nl:'samen met {b}',en:'together with {b}'},oldKept:{nl:'De vorige geluiden van deze bank staan er nog.',en:'The previous sounds of this bank are still there.'},
 r_accel:{nl:'gas erop',en:'accelerating'},r_cruise:{nl:'hoogste versnelling',en:'top gear'},r_decel:{nl:'gas los',en:'lifting off'},r_rev:{nl:'toeren maken',en:'revving'},r_idle:{nl:'stationair',en:'idle'},showSounds:{nl:'{n} geluiden',en:'{n} sounds'},
 hApply:{nl:'4. Toepassen',en:'4. Apply'},applyNote:{nl:'Bekijk eerst wat er verandert. Geluiden die in GTA Geluid al vervangen zijn blijven staan, tenzij je ze aanvinkt.',en:'First see what changes. Sounds already replaced in GTA Sound stay, unless you tick them.'},
 plan:{nl:'Bekijk wat er verandert',en:'See what changes'},empty:{nl:'Dit pakket heeft nog geen geluiden.',en:'This pack has no sounds yet.'},now:{nl:'Staat er nu',en:'In place now'},over:{nl:'overschrijven',en:'overwrite'},
 p_new:{nl:'nieuw',en:'new'},p_update:{nl:'bijwerken',en:'update'},p_conflict:{nl:'blijft zoals het is',en:'stays as it is'},p_missing:{nl:'niet meer in de game',en:'no longer in the game'},notReady:{nl:'{n} onderdelen zijn nog niet klaar en gaan niet mee.',en:'{n} parts are not ready yet and are left out.'},
 apply:{nl:'Toepassen',en:'Apply'},applied:{nl:'{n} geluiden staan klaar in GTA Geluid. Installeer ze daar in de game.',en:'{n} sounds are ready in GTA Sound. Install them into the game there.'},open:{nl:'Naar GTA Geluid',en:'Go to GTA Sound'},failed:{nl:'{n} geluiden zijn niet gelukt:',en:'{n} sounds failed:'},
 j_sounds:{nl:'Geluiden bewerken: {d} van {t}. {w}',en:'Processing sounds: {d} of {t}. {w}'},j_engines:{nl:'Motorbanken vullen: {d} van {t} klaar. {w}',en:'Filling engine banks: {d} of {t} done. {w}'},
 jd_done:{nl:'Klaar: {d} verwerkt, {e} mislukt.',en:'Done: {d} processed, {e} failed.'},jd_cancelled:{nl:'Gestopt na {d} van {t}. Wat klaar was, blijft bewaard.',en:'Stopped after {d} of {t}. What was finished is kept.'},ready:{nl:'Klaar voor gebruik.',en:'Ready.'},
});
const T=(k,v)=>I18N.t(k,v),$=id=>document.getElementById(id),esc=window.escHtml,BASE='/api/gta/soundpack/sa/packs';
let P=null,packs=[],groups=[],banks=[],targets=[],links=[],queue=[],plan=null,done=null,upload=null,timer=null,stopping=false,adjust=null;
const openSet=new Set();
async function api(u,o){const r=await fetch(u,o),t=await r.text();let j;try{j=JSON.parse(t)}catch{j=t}if(!r.ok)throw new Error(I18N.err((j&&j.detail)||t||r.status));return j}
const post=(u,b)=>api(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
const url=(p,q)=>`${BASE}/${P.id}${p}${q?'?'+new URLSearchParams(q):''}`;
const num=(n,d)=>Number(n).toLocaleString(I18N.lang==='en'?'en-GB':'nl-BE',{minimumFractionDigits:d,maximumFractionDigits:d});
const size=n=>n>=1e6?num(n/1e6,1)+' MB':num(n/1e3,0)+' kB',sec=n=>num(n,2)+' s';
const running=()=>!!(P&&P.job&&P.job.state==='running'),dis=()=>running()?'disabled':'';
const td=(label,html)=>`<td data-l="${esc(T(label))}"><span>${html}</span></td>`;
const say=(text,cls)=>{$('stat').className=cls||'muted';$('stat').textContent=text};
const play=u=>`<button class="mini" data-play="${esc(u)}">${T('listen')}</button>`;
const gname=k=>{const g=groups.find(x=>x.key===k);return g?I18N.pick(g.nl,g.en):k};
const sname=t=>t.label?`${t.label} (${t.name})`:t.name;
const fname=id=>(P.files.find(f=>f.id===id)||{}).name||'';
const original=path=>'/api/gta/audio/sa/original.ogg?path='+encodeURIComponent(path);
const table=(cols,rows)=>`<table class="r"><thead><tr>${cols.map(c=>`<th>${c?T(c):''}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table>`;
const details=(key,summary,body)=>`<details data-open="${esc(key)}" ${openSet.has(key)?'open':''}><summary>${summary}</summary>${body}</details>`;

function renderPacks(){
 $('pack').innerHTML=packs.map(p=>`<option value="${esc(p.id)}" ${P&&P.id===p.id?'selected':''}>${esc(p.name)}</option>`).join('');
 for(const id of ['pack','btnRename','btnDelete'])$(id).disabled=!P||running();
 $('btnNew').disabled=running();$('editor').classList.toggle('hidden',!P)}
function renderFiles(){
 const used=P.files.filter(f=>f.used).length;$('btnUp').disabled=running();
 $('upRes').innerHTML=!upload?'':`<p>${T('upOk',{n:upload.filter(f=>f.id&&!f.again).length})}</p>`+(upload.some(f=>f.why)?`<div class="bad">${T('upBad')}<ul>${upload.filter(f=>f.why).map(f=>`<li>${esc(f.name)}: ${esc(I18N.err(f.why))}</li>`).join('')}</ul></div>`:'');
 $('fileList').innerHTML=!P.files.length?'':details('files',T('nFiles',{n:P.files.length,u:used,b:size(P.bytes)}),`<div class="scroll">${table(['file','',''],P.files.map(f=>
  `<tr><td>${esc(f.name)} <small>${sec(f.seconds)}, ${f.stereo?'stereo':'mono'}</small></td><td>${play(url('/source.ogg',{file:f.id}))}</td><td>${f.used?`<small>${T('used')}</small>`:`<button class="mini" data-delfile="${esc(f.id)}" ${dis()}>${T('remove')}</button>`}</td></tr>`).join(''))}</div>`)}
function option(t,sel){const note=t.unit?T('inPack'):t.replaced?T('isRepl'):'';
 return `<option value="${esc(t.path)}" ${t.path===sel?'selected':''} ${t.readable?'':'disabled'}>${esc(t.bank.split('/').pop()+' · '+sname(t))}${note?` · ${esc(note)}`:''}</option>`}
function renderLinks(){
 const n=links.filter(l=>l.path).length;$('btnSug').disabled=running();
 $('links').innerHTML=!links.length?'':table(['file','toSound','right'],links.map((l,i)=>`<tr><td>${esc(fname(l.file))} ${play(url('/source.ogg',{file:l.file}))}${l.file_right?`<br><small>${T('hasRight',{f:esc(fname(l.file_right))})}</small>`:''}</td>
  ${td('toSound',`<select class="t" data-link="${i}" data-k="path"><option value="">${T('choose')}</option>${targets.map(t=>option(t,l.path)).join('')}</select>`)}
  ${td('right',`<select class="t" data-link="${i}" data-k="path_right"><option value="">${T('none')}</option>${targets.map(t=>option(t,l.path_right)).join('')}</select>`)}</tr>`).join(''))+
  `<div class="row" style="margin-top:8px"><button class="pri" id="btnLink" ${n&&!running()?'':'disabled'}>${T('link',{n})}</button><button id="btnCloseLinks">${T('hide')}</button></div>`}
function unitRow(u){const two=u.targets.length>1;
 const pair=f=>`<div class="pair">${u.targets.map((t,i)=>`<span>${two?`<small>${T(i?'right1':'left1')}</small> `:''}${f(t)}</span>`).join('')}</div>`;
 return `<tr><td>${u.targets.map(t=>esc(sname(t))).join('<br>')}<br><small>${esc(u.targets[0].bank)}${u.loop==null?'':', '+T(u.loop?'loop':'once')}</small></td>
  ${td('file',[...new Set(u.targets.map(t=>t.file))].map(f=>esc(fname(f))).join('<br>'))}
  ${td('orig',pair(t=>play(original(t.path))))}
  ${td('neu',u.state==='ok'?pair(t=>play(url('/sound.ogg',{path:t.path,v:P.changed}))):u.state==='error'?`<span class="bad">${esc(I18N.err(u.why))}</span>`:`<span class="muted">${T('todo')}</span>`)}
  <td><div class="row"><button class="mini" data-adjust="${esc(u.id)}">${T('settings')}</button><button class="mini" data-delunit="${esc(u.id)}" ${dis()}>${T('remove')}</button></div>
  ${u.lack_db>0?`<small class="warn">${T('lack',{n:num(u.lack_db,1)})}</small>`:''}</td></tr>
  ${adjust===u.id?`<tr class="sub"><td colspan="5"><div class="row">${[['start',u.start,0,120,.01],['end',u.end,0,120,.01],['gain',u.gain_db,-24,24,.5],...(u.loop?[['xf',u.xf_ms,5,500,5]]:[])].map(([k,v,a,b,s])=>
   `<label class="f">${T(k)}<input type="number" id="u_${k}" value="${esc(v)}" min="${a}" max="${b}" step="${s}"></label>`).join('')}<button class="pri" data-save="${esc(u.id)}" ${dis()}>${T('save')}</button></div></td></tr>`:''}`}
const gainRow=g=>`<div class="row" style="margin:8px 0"><label class="f">${T('groupGain')}<input type="number" step="0.5" min="-24" max="24" value="${esc(P.gains[g]||0)}" data-gain="${esc(g)}"></label><button data-setgain="${esc(g)}" ${dis()}>${T('set')}</button></div>`;
function renderUnits(){const by={};for(const u of P.units)(by[u.group]=by[u.group]||[]).push(u);
 $('units').innerHTML=(P.units.some(u=>u.state!=='ok')&&!running()?`<p><button id="btnRetry">${T('retry')}</button></p>`:'')+
  Object.entries(by).map(([g,us])=>details('g:'+g,`<b>${esc(gname(g))}</b> <small>${T('nSounds',{n:us.length})}</small>`,gainRow(g)+table(['sound','file','orig','neu',''],us.map(unitRow).join('')))).join('')}
const bankLabel=b=>b.bank.split('/').pop()+(b.vehicles.length?' · '+b.vehicles.slice(0,4).join(', ')+(b.vehicles.length>4?' +'+(b.vehicles.length-4):''):'')+(b.replaced?' · '+T('isRepl'):'');
function renderEngines(){const sel=$('eBank').value,file=$('eFile').value;
 $('eBank').innerHTML=banks.map(b=>`<option value="${esc(b.bank)}">${esc(bankLabel(b))}</option>`).join('');if(sel)$('eBank').value=sel;
 $('eFile').innerHTML=`<option value="">${T('byName')}</option>`+P.files.map(f=>`<option value="${esc(f.id)}">${esc(f.name)}</option>`).join('');$('eFile').value=P.files.some(f=>f.id===file)?file:'';
 $('eNameL').classList.toggle('hidden',!!$('eFile').value);
 $('btnFill').textContent=T('fill',{n:queue.length});$('btnFill').disabled=!queue.length||running();
 $('queue').innerHTML=queue.map((q,i)=>`<div class="row set"><code>${esc(q.bank)}</code><span>${esc(q.file?fname(q.file):q.name)}</span><small>${esc(q.cylinders)} cyl, ${T(q.engine)}${q.both?', '+T('both'):''}</small><button class="mini" data-unq="${i}">${T('remove')}</button></div>`).join('');
 $('engines').innerHTML=!P.engines.length?'':`<h3>${T('neu')}</h3>`+gainRow('engines')+P.engines.map(e=>`<div class="set"><div class="row"><code>${esc(e.bank)}</code><b>${esc(e.file?fname(e.file):e.name)}</b>
  <span class="${e.state==='ok'?'ok':e.state==='error'?'bad':'muted'}">${T('s_'+e.state)}</span>${e.from?`<small>${T('from',{b:esc(e.from)})}</small>`:''}<small>${esc(e.vehicles.slice(0,6).join(', '))}</small></div>
  ${e.error?`<div class="bad">${esc(I18N.err(e.error))}</div>`:''}${e.state!=='ok'&&e.sounds.length?`<small>${T('oldKept')}</small>`:''}
  ${e.videos.length?`<small>YouTube: ${e.videos.map(v=>esc(v.title)).join(' · ')}</small>`:''}
  ${e.sounds.length&&e.demo?`<div class="row" style="margin-top:6px"><span>${T('demo')}</span><small>${T('orig')}</small> ${play(url('/engine.ogg',{bank:e.bank,which:'original'}))}<small>${T('neu')}</small> ${play(url('/engine.ogg',{bank:e.bank,which:'new',v:P.changed}))}</div><small>${T('demoNote')}</small>`:''}
  ${e.sounds.length?details('e:'+e.bank,T('showSounds',{n:e.sounds.length}),table(['sound','orig','neu'],e.sounds.map(s=>`<tr><td>${esc(s.name)} <small>${s.role?T('r_'+s.role)+', ':''}${sec(s.seconds)}${s.rpm?', '+num(s.rpm,0)+' rpm':''}</small></td>${td('orig',play(original(s.path)))}${td('neu',play(url('/sound.ogg',{path:s.path,v:P.changed})))}</tr>`).join(''))):''}
  <div class="row" style="margin-top:6px">${e.sounds.length?`<label class="f">${T('gain')}<input type="number" step="0.5" min="-24" max="24" value="${esc(e.gain_db)}" data-egain="${esc(e.bank)}"></label><button class="mini" data-setegain="${esc(e.bank)}" ${dis()}>${T('set')}</button>`:''}
  ${e.from?'':`<button class="mini" data-again="${esc(e.bank)}" ${dis()}>${T('again')}</button>`}<button class="mini" data-delbank="${esc(e.bank)}" ${dis()}>${T('remove')}</button></div></div>`).join('')}
function renderPlan(){$('btnPlan').disabled=running();if(!plan){$('plan').innerHTML='';return}
 if(done){$('plan').innerHTML=`<p class="ok">${T('applied',{n:done.applied})} <a href="/gta-audio.html">${T('open')}</a></p>`+(done.errors.length?`<div class="bad">${T('failed',{n:done.errors.length})}<ul>${done.errors.map(e=>`<li>${esc(e.path.split('/').slice(-3).join('/'))}: ${esc(I18N.err(e.why))}</li>`).join('')}</ul></div>`:'');return}
 if(!plan.plan.length){$('plan').innerHTML=`<p class="muted">${T('empty')}</p>`;return}
 $('plan').innerHTML=table(['sound','now',''],plan.plan.map(x=>`<tr><td>${x.engine?`<code>${esc(x.bank)}</code> <small>${esc(x.vehicles.slice(0,6).join(', '))}</small>`:`${esc(x.names.join(' + '))} <small>${esc(x.bank)}</small>`}</td>
  ${td('now',esc(x.existing.join(', '))||`<small>${T('orig')}</small>`)}<td>${x.state==='conflict'?`<label class="c"><input type="checkbox" data-over="${esc(x.key)}"><span>${T('over')}</span></label> <small class="warn">${T('p_conflict')}</small>`:`<span class="${x.state==='missing'?'bad':'ok'}">${T('p_'+x.state)}</span>`}</td></tr>`).join(''))+
  (plan.not_ready?`<p class="warn">${T('notReady',{n:plan.not_ready})}</p>`:'')+`<div class="row" style="margin-top:8px"><button class="pri" id="btnApply" ${dis()}>${T('apply')}</button></div>`;
 applyButton()}
function applyButton(){const b=$('btnApply');if(b)b.disabled=running()||!(plan.sounds||document.querySelector('[data-over]:checked'))}
function render(){renderPacks();if(!P){say(T('noPack'));return}renderFiles();renderLinks();renderUnits();renderEngines();renderPlan();jobView()}
function jobView(){const j=P&&P.job,mine=j&&P&&j.pack===P.id,run=running();if(!run)stopping=false;
 $('btnStop').classList.toggle('hidden',!run||!mine);$('btnStop').disabled=stopping;$('bar').classList.toggle('hidden',!run);
 $('log').textContent=run&&j.log.length?I18N.pick(j.log.at(-1).nl,j.log.at(-1).en):'';
 if(run){$('bar').firstElementChild.style.width=(j.total?100*j.done/j.total:0)+'%';say(stopping?T('stopping'):T('j_'+j.kind,{d:j.done,t:j.total,w:j.now||''}))}
 else if(!mine)say(T('ready'));
 else if(j.state==='error')say(I18N.err(j.error),'bad');
 else say(T('jd_'+j.state,{d:j.done,t:j.total,e:j.errors}),j.state==='done'&&!j.errors?'ok':'warn');
 clearTimeout(timer);if(run)timer=setTimeout(poll,1000)}
async function poll(){try{const j=(await api(url('/job'))).job;if(j.state==='running'&&j.done===P.job.done){P.job=j;jobView()}else show(await api(url('')))}catch(e){say(e.message,'bad');timer=setTimeout(poll,5000)}}
function show(p){P=p;const x=packs.find(q=>q.id===p.id);if(x)x.name=p.name;render()}
async function pick(id){links=[];queue=[];plan=done=upload=adjust=null;P=null;clearTimeout(timer);if(id){localStorage.setItem('modlab-soundpack',id);P=await api(`${BASE}/${id}`);banks=(await api(url('/banks'))).banks}render()}
async function load(){packs=(await api(BASE)).packs;const last=localStorage.getItem('modlab-soundpack');await pick((packs.find(p=>p.id===last)||packs[0]||{}).id)}
const fields=e=>({bank:e.bank,file:e.file,name:e.name,cylinders:e.cylinders,engine:e.engine,both:e.both,make:e.make,wish:e.wish,regions:e.regions,bass_db:e.bass_db,tame_db:e.tame_db,quiet_db:e.quiet_db,crackle:e.crackle,semitones:e.semitones});
const act=fn=>async ev=>{try{await fn(ev)}catch(e){say(e.message,'bad');$('stat').scrollIntoView({block:'center'})}};
const changed=p=>{plan=done=null;show(p)};

$('pack').onchange=act(()=>pick($('pack').value));
$('btnNew').onclick=act(async()=>{const p=await post(BASE,{name:$('newName').value});$('newName').value='';packs.unshift(p);await pick(p.id)});
$('btnRename').onclick=act(async()=>{show(await post(url('/rename'),{name:$('newName').value}));$('newName').value=''});
$('btnDelete').onclick=act(async()=>{if(!confirm(T('confirmDel',{n:P.name})))return;await post(url('/delete'));await load()});
$('btnStop').onclick=act(async()=>{stopping=true;jobView();await post(url('/cancel'))});
async function send(files){if(!files.length)return;const f=new FormData();for(const x of files)f.append('files',x);$('btnUp').disabled=true;say(T('uploading'));
 try{const r=await api(url('/files'),{method:'POST',body:f});upload=r.files;$('files').value='';show(r.pack)}finally{$('btnUp').disabled=running()}}
$('btnUp').onclick=act(()=>send($('files').files));
for(const [n,on] of [['dragover',1],['dragleave',0],['drop',0]])$('drop').addEventListener(n,ev=>{ev.preventDefault();$('drop').classList.toggle('over',!!on)});
$('drop').addEventListener('drop',act(ev=>send(ev.dataTransfer.files)));
$('group').onchange=()=>{links=[];renderLinks()};
$('btnSug').onclick=act(async()=>{const group=$('group').value;targets=(await api(url('/targets',{group}))).sounds;links=(await post(url('/suggest'),{group})).links;renderLinks();if(!links.length)$('links').innerHTML=`<p class="muted">${T('noFree')}</p>`});
$('eFile').onchange=renderEngines;
$('btnAdd').onclick=act(()=>{const file=$('eFile').value||null,name=$('eName').value.trim();if(!file&&name.length<3)throw new Error(T('needCar'));
 const q={bank:$('eBank').value,file,name:file?'':name,cylinders:+$('eCyl').value,engine:$('eType').value,both:$('eBoth').checked};for(const k of ['bass_db','tame_db','quiet_db','crackle','semitones'])q[k]=+$('e_'+k).value;
 queue=queue.filter(x=>x.bank!==q.bank).concat(q);renderEngines()});
$('btnFill').onclick=act(async()=>{const p=await post(url('/engines'),{banks:queue});queue=[];changed(p)});
$('btnPlan').onclick=act(async()=>{done=null;plan=await post(url('/apply'),{});renderPlan()});
$('editor').addEventListener('toggle',ev=>{const k=ev.target.dataset.open;if(k)ev.target.open?openSet.add(k):openSet.delete(k)},true);
$('editor').addEventListener('change',ev=>{const d=ev.target.dataset;
 if(d.link){const l=links[+d.link];l[d.k]=ev.target.value||null;if(d.k==='path'&&!l.file_right){const t=targets.find(x=>x.path===l.path);l.path_right=t&&t.right||null}renderLinks()}
 if(d.over)applyButton()});
$('editor').addEventListener('click',act(async ev=>{const b=ev.target.closest('button');if(!b)return;const d=b.dataset,val=s=>+document.querySelector(s).value;
 if(d.play){const a=document.createElement('audio');a.controls=a.autoplay=true;a.src=d.play;b.replaceWith(a)}
 else if(d.delfile)show(await post(url('/files/delete'),{files:[d.delfile]}));
 else if(b.id==='btnLink'){const rows=links.filter(l=>l.path);openSet.add('g:'+$('group').value);const p=await post(url('/link'),{links:rows});links=[];changed(p)}
 else if(b.id==='btnCloseLinks'){links=[];renderLinks()}
 else if(b.id==='btnRetry')changed(await post(url('/retry')));
 else if(d.adjust){adjust=adjust===d.adjust?null:d.adjust;renderUnits()}
 else if(d.save){const u=P.units.find(x=>x.id===d.save);changed(await post(url('/unit'),{id:u.id,start:val('#u_start'),end:val('#u_end'),gain_db:val('#u_gain'),xf_ms:u.loop?val('#u_xf'):u.xf_ms}))}
 else if(d.delunit)changed(await post(url('/remove'),{units:[d.delunit]}));
 else if(d.delbank)changed(await post(url('/remove'),{banks:[d.delbank]}));
 else if(d.setgain)changed(await post(url('/gain'),{group:d.setgain,db:val(`[data-gain="${d.setgain}"]`)}));
 else if(d.setegain)changed(await post(url('/engine-gain'),{bank:d.setegain,gain_db:val(`[data-egain="${d.setegain}"]`)}));
 else if(d.again)changed(await post(url('/engines'),{banks:[fields(P.engines.find(e=>e.bank===d.again))]}));
 else if(d.unq){queue.splice(+d.unq,1);renderEngines()}
 else if(b.id==='btnApply'){const overwrite=[...document.querySelectorAll('[data-over]:checked')].map(x=>x.dataset.over);b.disabled=true;done=await post(url('/apply'),{dry_run:false,overwrite});renderPlan()}
}));
function fillGroups(){const v=$('group').value;$('group').innerHTML=groups.map(g=>`<option value="${esc(g.key)}">${esc(I18N.pick(g.nl,g.en))}</option>`).join('');$('group').value=v||'weapons'}
I18N.onchange(()=>{fillGroups();render()});
$('langsw').innerHTML=I18N.switcher();I18N.apply();
act(async()=>{groups=(await api('/api/gta/soundpack/sa/groups')).groups;fillGroups();await load()})();

'use strict';
const $=id=>document.getElementById(id), v=$('film'), can=$('overlay'), c=can.getContext('2d');
let guesses=[],bumperTargets=[],pressedBumper=null;
let focusedShot=null;
let cams=[],current=0,demo=false,busy=false,output=null,events=[],mark=null,drag=null,truth=[],cancelled=false;
const view=()=>cams[current],conf=()=>view().config, time=()=>v.currentTime-conf().start;
const fmt=t=>{const cs=Math.round(Math.max(t,0)*100);return Math.floor(cs/6000)+':'+(cs%6000/100).toFixed(2).padStart(5,'0')};
const percent=x=>(x*100).toFixed(1)+'%';
const dot=side=>'<span class="dot '+side+'"></span>';
const teams=()=>[...new Map(cams.flatMap(a=>a.config.robots.map(r=>[r.team,r]))).values()];
const names={made:'Made',miss:'Miss',unknown:'Unknown'};
const escapeText=s=>String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
function message(s=''){$('notice').hidden=!s;$('notice').textContent=s}
function modal(title,html){$('dialogTitle').textContent=title;$('body').innerHTML=html;$('dialog').showModal()}
$('close').onclick=()=>$('dialog').close();
$('help').onclick=()=>modal('Scouting a match',`<ol>
<li><b>Open videos.</b> Choose one to four fixed angles of the same match. H.264 MP4 works best. For rapid volleys, aim for 60 fps or more. Split camera cuts and crop broadcast mosaics before import.</li>
<li><b>Sync the start.</b> Pause each view on the same instant just before shooting. Select Set start here. Use the frame buttons to refine the timing.</li>
<li><b>Check the overlay.</b> Scan field uses AprilTags and can fall back to field landmarks. Verify the HUB openings. Use Four corners for a full field or draw the clear upper opening for a partial view. Each HUB helps set the size of distant FUEL. Use Check FUEL to inspect a paused frame. To set a size manually, zoom in up to 10× and outline a ball.</li>
<li><b>Confirm teams.</b> Find bumpers can read all six team numbers from a full-width broadcast banner. Check the suggested roster and bumper boxes. Use Review roster to correct the numbers or Set roster to enter them manually. For a robot entering late, pause on its first clear frame and use Add robot.</li>
<li><b>Analyze.</b> High BPS follows every decoded frame. Detail runs the primary detector on every frame even on CPU. Fast and Balanced sample less often. Your PC processes the video. In phone mode, Share setup lets you switch devices.</li>
<li><b>Review.</b> Bright cyan rings show flight candidates. Other FUEL shows nearby or stationary balls in faint rings. Tap a gold trail or a time in the shot log to replay one flight. Use Launch and Last seen to check both ends. Check other shooters lets you revisit flights excluded from this view. Export before changing a track, analyzing again or closing the PC session.</li>
<li><b>Check tracking gaps.</b> Tap an amber marker below the scrubber. Jump to the start or the first recovered frame. To restart the track, pause on a clear view of the selected bumper, tap Mark here, outline it and analyze again.</li>
</ol><p>Peak 1 s is the largest one-second launch count. Burst BPS estimates sustained cadence over at least half a second. Coverage measures how often a track was followed. Check identities when robots overlap. HUB entries are estimates and can be uncertain when balls merge or leave the frame.</p><button id="guideSample" class="wide">Try a practice clip</button>`);
function nav(id){
 for(const n of ['desk','log','score'])$(n).hidden=id!==n;
 document.querySelectorAll('[data-nav]').forEach(b=>b.classList.toggle('active',b.dataset.nav===id));
 if(id!=='desk')v.pause();
 if(id==='log')drawLog();
}
document.querySelectorAll('[data-nav]').forEach(b=>b.onclick=()=>nav(b.dataset.nav));
function invalidate(){
 output=null;events=[];mark=null;drag=null;focusedShot=null;$('flightPanel').hidden=true;
 $('metrics').innerHTML='<h3>Awaiting predictions</h3><p>Analyze a match first. The target is at least 80% for both attempt and made-shot F1. This measures shot events and team attribution, not continuous robot identity.</p>';
}
function confirmClear(){return !output||confirm('Discard these results and corrections? Export first to keep them.')}
function init(a,isDemo,title){
 v.pause();for(const o of cams)if(o.file)URL.revokeObjectURL(o.url);
 cams=a;demo=isDemo;invalidate();message();nav('desk');
 $('source').textContent=(demo?'SYNTHETIC PRACTICE':'LOCAL MATCH')+'  /  '+cams.length+' VIEW'+(cams.length>1?'S':'');
 $('match').textContent=title;
 $('truth').value=demo?['team,time,result',...truth.map(e=>[e.team,e.time,e.result].join(','))].join('\n'):'';
 $('reset').hidden=true;$('welcome').hidden=true;$('workspace').hidden=$('breakdown').hidden=false;
 switchView(0);
}
const practiceNames={distant:'Distant FUEL',gaps:'Tracking gaps',twin:'Twin streams',dense:'Dense volleys',rapid:'Rapid fire',practice:'Two-angle demo'};
function choosePractice(){
 if(busy||restoring||saving)return;
 modal('Try a practice clip','<p>These generated clips have known release times. Each one is already set up. Pick a test and run Analyze match.</p><div class="sampleChoices">'+
 Object.entries({distant:'Two very different ball sizes in one view',gaps:'Two hidden bumpers and three gaps',twin:'Simultaneous streams up to 30 BPS',dense:'16 and 20 BPS',rapid:'12 and 15 BPS',practice:'Slower shooting from two cameras'}).map(([key,detail])=>'<button data-sample="'+key+'"><b>'+practiceNames[key]+'</b><span>'+detail+'</span></button>').join('')+'</div>');
 document.querySelectorAll('[data-sample]').forEach(b=>b.onclick=()=>{
   if(cams.length&&!confirm('Replace this setup with a practice clip? Export any changes you want to keep first.'))return;
   $('dialog').close();practice(b.dataset.sample)
 })
}
$('trySample').onclick=choosePractice;
$('body').addEventListener('click',e=>{if(e.target.id==='guideSample'){$('dialog').close();choosePractice()}});
async function practice(sample='practice'){
 if(!Object.hasOwn(practiceNames,sample)||busy)return;
 try{
  const data=await getData(sample+'.json');truth=data.truth;
  $('mode').value='rapid';
  init(data.views.map((config,i)=>({config,sample,stepRate:sample==='practice'?30:60,url:sample+i+'.mp4',name:'Practice camera '+(i+1)})),true,practiceNames[sample])
 }catch(e){message(e.message)}
}
$('reset').onclick=()=>{if(confirmClear())practice()};
let append=false;
$('import').onclick=()=>{append=false;$('files').click()};
$('addCam').onclick=()=>{append=true;$('files').click()};
$('files').onchange=()=>{
 const files=[...$('files').files];$('files').value='';
 if(!files.length||!confirmClear())return;
 if(files.some(f=>!f.type.startsWith('video/')&&!/\.(mkv|mp4|mov|avi|m4v|webm)$/i.test(f.name)))return message('Choose video files. H.264 MP4 is recommended.');
 if(files.length+(append?cams.length:0)>4)return message('Use up to four views per match.');
  const fresh=files.map(file=>({file,url:URL.createObjectURL(file),name:file.name,config:{hubs:{},robots:[],start:0,length:180,roster:append?view()?.config.roster:undefined}}));
 if(append){invalidate();cams.push(...fresh);$('source').textContent='LOCAL MATCH  /  '+cams.length+' VIEWS';nav('desk');switchView(cams.length-fresh.length)}
 else init(fresh,false,files[0].name.replace(/\.[^.]+$/,''));
};
$('removeCam').onclick=()=>{
 if(cams.length<2||!confirmClear())return;
 invalidate();URL.revokeObjectURL(view().url);cams.splice(current,1);$('source').textContent='LOCAL MATCH  /  '+cams.length+' VIEW'+(cams.length>1?'S':'');switchView(0)
};
function switchView(i,seek=0){
 resetZoom();
 guesses=[];v.pause();current=i;mark=null;drag=null;message();
 const o=view();
 v.onloadeddata=()=>{if(o===view()&&!o.tried&&!demo&&!output&&!mark&&!busy)firstLook(o)};
 v.onloadedmetadata=()=>{
   o.aspect=v.videoWidth/v.videoHeight;
   const a=v.videoWidth/v.videoHeight,box=can.parentElement.style;
   box.width=Math.min(100,a*56.25)+'%';box.height=Math.min(100,1600/9/a)+'%';
   can.width=v.videoWidth;can.height=v.videoHeight;
   $('duration').textContent=fmt(v.duration);$('seek').max=v.duration;
   v.currentTime=Math.min(v.duration,Math.max(0,conf().start+seek));v.playbackRate=+$('speed').value;
   $('meta').textContent=v.videoWidth+' × '+v.videoHeight+'  ·  '+view().name.slice(0,48);
   render();paint()
 };
 v.onerror=()=>message('This video cannot play in your browser. Convert it to H.264 MP4 and open it again.');
 v.src=view().url;v.load();render()
}
$('play').onclick=()=>v.paused?v.play().catch(()=>message('Cannot play this clip.')):v.pause();
v.onplay=()=>{$('play').textContent='Ⅱ';tick()};
v.onpause=()=>{$('play').textContent='▶';paint()};
v.onseeked=()=>paint();
$('speed').onchange=()=>v.playbackRate=+$('speed').value;
$('seek').oninput=()=>v.currentTime=+$('seek').value;
$('show').onchange=()=>paint();
function tick(){paint();if(!v.paused)requestAnimationFrame(tick)}
function nearest(path,t){
 let a=0,b=path.length-1;
 while(a<b){let m=(a+b)>>1;if(path[m][0]<t)a=m+1;else b=m}
 return a&&t-path[a-1][0]<path[a][0]-t?path[a-1]:path[a];
}
// Keep labels readable in CSS pixels, including when the video is zoomed.
// Reserve bumper and rim rectangles first. Prefer labels below robots and
// away from the upper edge of the HUB where flights have to be checked.
function overlayLabels(W,H,screen,unit){
 const pending=[],taken=[];
 const viewport=can.closest('.screen').getBoundingClientRect();
 const x0=Math.max(0,(viewport.left-screen.left)*unit),x1=Math.min(W,(viewport.right-screen.left)*unit);
 const y0=Math.max(0,(viewport.top-screen.top)*unit),y1=Math.min(H,(viewport.bottom-screen.top)*unit);
 const px=Math.max(5.5,unit*Math.min(13,Math.max(10,screen.width*.014)));
 const gap=.32*px;
 function add(b,color,text,hub=false,guess=null){
  const [x,y,w,h]=[b[0]*W,b[1]*H,b[2]*W,b[3]*H];
  if(x+w<x0||y+h<y0||x>x1||y>y1)return;
  taken.push([x,y,w,h]);pending.push({x,y,w,h,color,text,hub,guess})
 }
 function draw(){
  c.save();c.font='bold '+px+'px Segoe UI, sans-serif';
  for(const {x,y,w,h,color,text,hub,guess} of pending){
   const a=c.measureText(text).width+.86*px,b=1.48*px;
   const mx=x+w/2,my=y+h/2,mid=mx-a/2;
   const up=y-b-gap,down=y+h+gap,left=x-a-gap,right=x+w+gap;
   const options=hub?[[mid,up],[right,my-b/2],[left,my-b/2],[mid,down]]:
                     [[mid,down],[left,my-b/2],[right,my-b/2],[mid,up]];
   for(const shift of [0,-a*.62,a*.62,-a,a]){
    for(const d of [0,1,2,3])options.push([mid+shift,down+d*(b+gap)],[mid+shift,up-d*(b+gap)])
   }
   let best,lowest=Infinity;
   for(const [u,v] of options){
    const l=Math.max(x0,Math.min(u,x1-a)),top=Math.max(y0,Math.min(v,y1-b));
    const dx=Math.max(0,l-mx,mx-l-a),dy=Math.max(0,top-my,my-top-b);
    let loss=Math.hypot(dx,dy)+Math.abs(l-u)+Math.abs(top-v);
    for(const [p,q,r,s] of taken){
     const du=Math.min(l+a,p+r)-Math.max(l,p),dv=Math.min(top+b,q+s)-Math.max(top,q);
     if(du>-gap*.6&&dv>-gap*.6)loss+=W+Math.max(0,du)*Math.max(0,dv)/px
    }
    if(loss<lowest){best=[l,top];lowest=loss}
    if(loss<W&&u===l&&v===top)break
   }
   const [l,top]=best;
   if(guess)bumperTargets.push({guess,label:[l,top,a,b],bumper:[x,y,w,h]});
   taken.push([l,top,a,b]);
   const tx=Math.min(l+a,Math.max(l,mx)),ty=Math.min(top+b,Math.max(top,my));
   c.beginPath();c.moveTo(Math.min(x+w,Math.max(x,tx)),Math.min(y+h,Math.max(y,ty)));c.lineTo(tx,ty);
   c.lineWidth=px*.12;c.strokeStyle=color;c.stroke();
   c.fillStyle=color;c.fillRect(l,top,a,b);
   c.fillStyle='#0d1419';c.fillText(text,l+.43*px,top+1.09*px)
  }
  c.restore()
 }
 return {add,draw}
}
function paint(){
 bumperTargets=[];
 if(!cams.length)return;
 const W=can.width,H=can.height,t=time(),data=output?.views[current];
 const screen=can.getBoundingClientRect(),unit=W/(screen.width||W);
 const s=Math.max(.24,Math.min(Math.max(.55,W/1280),unit*.89));
 const labels=overlayLabels(W,H,screen,unit);
 $('clock').textContent=fmt(v.currentTime);$('seek').value=v.currentTime;
 updateGapTime(t);
 c.clearRect(0,0,W,H);
 if(!$('show').checked&&!mark){$('fuelCount').textContent='';return}
 function box(b,side,text,fade=false,hub=false,outline=true,guess=null){
   let [x,y,w,h]=[b[0]*W,b[1]*H,b[2]*W,b[3]*H],color=side==='red'?'#ff757f':side==='blue'?'#79baff':'#c4fa68';
   c.save();c.lineWidth=2.6*s;c.strokeStyle=color;
   if(fade)c.setLineDash([6*s,6*s]);
   if(outline)c.strokeRect(x,y,w,h);
   c.restore();
   if(side!=='draw')labels.add(b,color,text,hub,guess)
 }
 if(mark?.type==='sample'){
   $('fuelCount').textContent='';
   if(drag)box(rect(drag.a,drag.b),'draw','');
   return
 }
 c.save();
 if(data?.motion?.length){
  const [,a,b,tx,ty]=nearest(data.motion,t);
  c.transform(a,b,-b,a,tx*W,ty*H)
 }
 drawRegistration(view(),W,H,s);
 for(let [side,b] of Object.entries(conf().hubs))box(b,side,b[2]*screen.width<42?'HUB':side.toUpperCase()+' HUB',false,true,!view().fit?.rims[side]||!!view().manual?.[side]);
 for(const r of conf().robots){
   const track=data?.tracks[r.team];
   if(track&&t>=0&&t<=data.duration){
     const [u,x,y,w,h,q]=nearest(track,t);
     const rate=rateAt(r.team,t);
     if(q>0)box([x-w/2,y-h/2,w,h],r.side,r.team+(q<.36?' ?':'')+(rate||w*screen.width>=58?' · '+rate+' BPS':''),q<.36);
   }else if(Math.abs(t-(r.first||0))<.12)box(r.box,r.side,r.team)
 }
 if(!output&&!mark&&Math.abs(t)<.12)guesses.forEach((g,i)=>box(g.box,g.side,'#'+(i+1)+(g.team?' · '+g.team+'?':''),true,false,true,g));
 labels.draw();
 if(data&&$('paths').checked&&!focusedShot)for(const e of activeFlights){
   if(t+.0006<e.time)break;
   if(t>e.end+.22)continue;
   c.beginPath();c.strokeStyle='#fff17bc7';c.lineWidth=2.2*s;let p;
   for(const q of e.path){if(q[0]>t+.0006)break;if(q[0]<t-.33)continue;p=q;c.lineTo(q[1]*W,q[2]*H)}
   c.stroke();if(p&&!$('showFuel').checked){c.beginPath();c.arc(p[1]*W,p[2]*H,10*s,0,Math.PI*2);c.stroke()}
 }
 drawFuel(data,t,W,H,s);
 if(focusedShot&&data&&$('paths').checked)drawSelectedFlight(t,W,H,s);
 c.restore();
 for(const r of conf().robots)for(const a of r.anchors||[]){
   if(Math.abs(t-a.time)<.52/frameRate())box(a.box,'draw',r.team+' · anchor')
 }
 if(drag)box(rect(drag.a,drag.b),'draw',mark?.type==='sample'?'FUEL':'Selection')
}
function coord(e){const b=can.getBoundingClientRect();return [Math.min(1,Math.max(0,(e.clientX-b.left)/b.width)),Math.min(1,Math.max(0,(e.clientY-b.top)/b.height))]}
function rect(a,b){return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(a[0]-b[0]),Math.abs(a[1]-b[1])]}
function begin(obj){guesses=[];v.pause();if(!onThisFrame(obj)&&Math.abs(time()-(obj.first||0))>.0001)v.currentTime=conf().start+(obj.first||0);mark=obj;$('show').checked=true;render();
 if(matchMedia('(pointer:coarse), (max-width:850px)').matches)can.closest('.screen').scrollIntoView({block:'center',behavior:'smooth'})
}
// Use the actual label positions after overlap avoidance and zoom. Wait for
// pointer-up so a vertical swipe on the phone never confirms a suggestion.
function bumperAt(e){
 if(!bumperTargets.length||!v.paused||v.seeking||mark||busy||output||Math.abs(time())>=.12)return;
 const [u,vv]=coord(e),x=u*can.width,y=vv*can.height;
 const hit=([a,b,w,h])=>x>=a&&x<=a+w&&y>=b&&y<=b+h;
 const target=bumperTargets.find(t=>hit(t.label))||bumperTargets.find(t=>hit(t.bumper));
 if(target&&guesses.includes(target.guess))return target.guess
}
if(typeof ResizeObserver==='function')new ResizeObserver(()=>{if(cams.length&&v.videoWidth)paint()}).observe(can);
can.onpointerdown=e=>{
 pressedBumper=null;
 if(zoomPicking){zoomAt(coord(e));return}
 if(!mark&&!output){pressedBumper=bumperAt(e);return}
 if(!mark&&output&&!drag&&!v.seeking&&$('show').checked&&$('paths').checked){pickFlight(coord(e));return}
 if(!mark||drag||v.readyState<2||v.seeking)return;
 v.pause();
 if(!onThisFrame(mark)&&Math.abs(time()-(mark.first||0))>.015){v.currentTime=conf().start+(mark.first||0);return}
 if(mark.type==='corners'){cornerClick(coord(e));return}
 can.setPointerCapture(e.pointerId);drag={a:coord(e),b:coord(e),pointer:e.pointerId}
};
can.onpointermove=e=>{if(drag){drag.b=coord(e);paint()}};
can.onpointercancel=()=>{pressedBumper=null;drag=null;paint()};
can.onpointerup=e=>{
 if(pressedBumper){
   const guess=pressedBumper;pressedBumper=null;
   if(guess===bumperAt(e))robotForm(undefined,guess);
   return
 }
 if(!drag||!mark||e.pointerId!==drag.pointer)return;
 const box=rect(drag.a,coord(e));drag=null;
 if(mark.type==='sample'){takeSample(box);return}
 if(box[2]<.003||box[3]<.001||box[2]*can.width<5||box[3]*can.height<1.8){message('Zoom in and outline the full opening or bumper.');paint();return}
 if(mark.type==='anchor'){addAnchor(box);return}
 if(mark.type==='hub'){conf().hubs[mark.side]=box;view().manual??={};view().manual[mark.side]=true;if(conf().throats)delete conf().throats[mark.side]}
 else {const r={side:mark.side,team:mark.team,box,first:mark.first||0};if(mark.index==null)conf().robots.push(r);else {r.anchors=conf().robots[mark.index].anchors;conf().robots[mark.index]=r}}
 mark=null;message();render()
};
async function firstLook(o){
 const stamp=o.config.start;
 await scanFrame();
 if(o===view()&&o.config.start===stamp&&!o.config.robots.length&&!demo&&!output&&!mark&&!busy&&v.paused&&!v.seeking&&Math.abs(time())<.015&&!$('dialog').open)await suggest(true)
}
async function suggest(automatic=false){
 const source=view(),stamp=conf().start,request=Symbol();
 if(source.reading)return;
 try{
  source.reading=request;render();
  message();v.pause();$('show').checked=true;
  if(Math.abs(time())>.005||v.seeking)await new Promise(resolve=>{v.addEventListener('seeked',resolve,{once:true});v.currentTime=conf().start});
  if(source!==view()||source.reading!==request)return;
  const cv=document.createElement('canvas');cv.width=Math.min(v.videoWidth,2400);cv.height=Math.round(cv.width*v.videoHeight/v.videoWidth);
  cv.getContext('2d').drawImage(v,0,0,cv.width,cv.height);
  const img=await new Promise(resolve=>cv.toBlob(resolve,'image/jpeg',.95));
  const info=await post('suggest',img,{'X-Arc-Roster':JSON.stringify(source.config.roster||{}),
    'X-Arc-Scoreboard':source.skipBanner?'0':'1'});
  if(source!==view()||source.reading!==request||output||busy||mark||Math.abs(time())>.04||!v.paused||source.config.start!==stamp)return;
  source.banner=info.roster||null;
  const found=Array.isArray(info)?info:info.bumpers;
  guesses=found.filter(g=>!conf().robots.some(r=>Math.abs(r.box[0]-g.box[0])<g.box[2]*.4&&Math.abs(r.box[1]-g.box[1])<g.box[3]));
  if(!guesses.length&&!automatic)message('No additional bumpers found. Use Add robot to mark a strip by hand.');
  render()
 }catch(e){if(!automatic&&source===view())message('Could not read the start frame. Pause on a clear view or mark a bumper manually.')}
 finally{if(source.reading===request){source.reading=false;if(source===view())render()}}
}

function readyBumpers(){
 const roster=conf().roster||view().banner;
 if(!roster)return [];
 return guesses.filter(g=>g.team&&g.reader==='roster'&&g.readScore>=.94&&
   roster[g.side]?.includes(g.team)&&!conf().robots.some(r=>r.team===g.team)&&
   !teams().some(r=>r.team===g.team&&r.side!==g.side)).slice(0,6-conf().robots.length)
}

function addSuggested(){
 const selected=readyBumpers();
 for(const {team,side,box} of selected)conf().robots.push({team,side,box});
 guesses=guesses.filter(g=>!selected.includes(g));
 if(conf().robots.length>=6)guesses=[];
 render()
}
function robotForm(i,guess){
 v.pause();
 const r=conf().robots[i];
 modal(r?'Edit robot':'Add robot','<form id="robotForm"><label>Team number<input id="number" type="text" inputmode="numeric" pattern="[0-9]{1,5}" required maxlength="5" value="'+(r?.team||'')+'" autofocus></label><label>Alliance<select id="side"><option value="red">Red</option><option value="blue">Blue</option></select></label><p>After continuing, drag across the full colored bumper strip at the start frame.</p><p class="warn" id="issue"></p><div class="actions">'+(r?'<button type="button" class="danger" id="removeR">Remove</button>':'')+'<button class="bright">Mark bumper</button></div></form>');
 if(!guess&&!r&&time()>.015&&time()<conf().length){
   $('robotForm').querySelector('p').insertAdjacentHTML('beforebegin','<label><input type="checkbox" id="late" checked> First visible here · '+fmt(time())+'</label>');
   $('robotForm').querySelector('p').textContent='Mark the bumper here if the robot entered the view late. Uncheck to mark it at the synchronized start.'
 }
 if(r?.first)$('robotForm').querySelector('p').textContent='Redraw the bumper at its first visible frame, '+fmt(r.first)+'.';
 if(guess){
   $('side').value=guess.side;
   if(guess.team)$('number').value=guess.team;
   $('robotForm').querySelector('p').textContent=guess.team?'Check the suggested number, bumper and alliance before accepting.':'Check the suggested bumper and alliance, then enter the team number.';
   $('robotForm').querySelector('button.bright').textContent='Use bumper';
 }
 if(r){$('side').value=r.side;$('removeR').onclick=()=>{conf().robots.splice(i,1);$('dialog').close();render()}}
 $('robotForm').onsubmit=e=>{
  e.preventDefault();const team=$('number').value,side=$('side').value;
  if(conf().robots.some((a,j)=>i!==j&&a.team===team)||cams.some((o,k)=>k!==current&&o.config.robots.some(a=>a.team===team&&a.side!==side))){$('issue').textContent='Use a unique team with the same alliance across views.';return}
  $('dialog').close();
  if(guess){conf().robots.push({team,side,box:guess.box});guesses=guesses.filter(g=>g!==guess);if(conf().robots.length>=6)guesses=[];render()}
  else begin({type:'robot',team,side,index:i,first:r?.first||($('late')?.checked?+time().toFixed(4):0)})
 };
}
function valid(o){return o.config.robots.length&&o.config.robots.every(r=>o.config.hubs[r.side])}
function render(){
 if(!cams.length)return;
 $('tabs').innerHTML=cams.map((a,i)=>'<button data-camera="'+i+'" class="'+(i===current?'active':'')+'">View '+(i+1)+'</button>').join('');
 document.querySelectorAll('[data-camera]').forEach(b=>b.onclick=()=>switchView(+b.dataset.camera,output?time():0));
 $('addCam').hidden=demo||cams.length>=4||busy;$('removeCam').hidden=demo||cams.length<2||busy;
 $('import').disabled=$('reset').disabled=busy;
 can.classList.toggle('draw',!!mark||zoomPicking);
 const a=conf(),res=output?.views[current];
 prepareFlights(res);
 showGaps(res);
 let html='<div class="between"><h2>'+(output?'Match review':'Camera setup')+'</h2><span class="pill">VIEW '+(current+1)+'</span></div>';
 if(output){
   const flagged=events.filter(e=>e.review).length;
   html+='<p>'+events.length+' attempts across '+cams.length+' view'+(cams.length>1?'s':'')+'. '+flagged+' flagged for review.</p><div class="pair"><button id="openLog">Shot log</button><button id="manual">＋ Add shot</button></div><div class="sub">Tracking coverage</div>';
   for(const r of a.robots)html+='<div class="between line"><span>'+dot(r.side)+r.team+'</span><strong>'+percent(res.coverage[r.team])+'</strong></div>';
   if(otherFlights.length)html+='<p>'+otherFlights.length+' possible launches closer to a different bumper were left out of this view.</p><button id="checkOther">Check other shooters</button>';
   if(res.sourceFPS<50&&$('mode').value==='rapid')html+='<p class="warn">Below 50 fps. Fast volleys can overlap between frames.</p>';
   if(res.unlocked)html+='<p class="warn">Motion alignment lost for '+res.unlocked+' frames. Inspect those tracks.</p>';
   html+='<p>'+res.sourceFPS+' fps input. Coverage measures how often the tracker followed a bumper. Check identities on video.</p><div class="pair"><button id="recal">Edit setup</button><button id="tracksCsv">Export tracks</button></div>'
 }else{
   const practiceHint=view().sample==='gaps'?'Analyze this view, then tap the amber markers under the video to review the three gaps.':view().sample==='distant'?'Watch the small red shooter in View 1. Run the analysis, then tap a flight to zoom in.':'Two synchronized practice clips are ready. Run the analysis or open your own match.';
   html+='<p>'+(demo?practiceHint:'Sync the views, check the HUB outlines, then assign the robot bumpers.')+'</p>';
   if(!demo)html+='<div class="between"><button id="sync" class="small">Set start here</button><button class="minor" id="jumpStart">'+fmt(a.start)+'</button></div><div class="between range"><label for="length">Analyze for (seconds)</label><input type="number" id="length" min="1" max="14400" value="'+a.length+'"></div>';
   if(!demo)html+=fieldPanel(view());
   html+='<div class="sub">HUB openings</div><div class="pair">'+['red','blue'].map(side=>'<button data-hub="'+side+'">'+dot(side)+(side==='red'?'Red':'Blue')+' HUB '+(a.hubs[side]?'✓':'＋')+'</button>').join('')+'</div>';
   html+='<div class="between"><div class="sub">Robots &nbsp; '+a.robots.length+' / 6</div></div>';
   html+=a.robots.map((r,i)=>'<div class="line">'+dot(r.side)+'<b>'+r.team+'</b><span class="muted">'+(r.side==='red'?'Red':'Blue')+(r.first?' · '+fmt(r.first):'')+'</span><button class="minor" data-edit="'+i+'">Edit</button></div>').join('');
   if(!demo&&!mark&&a.robots.length<6){
    const banner=view().banner;
    const rosterLabel=a.roster?'Edit roster':banner?'Review roster':'Set roster';
    html+='<div class="pair register"><button id="suggest" '+(view().reading?'disabled':'')+'>'+(view().reading?'Reading…':'Find bumpers')+'</button><button id="roster" '+(view().reading?'disabled':'')+'>'+rosterLabel+'</button></div>';
    if(banner&&!a.roster){
     html+='<div class="note" id="bannerRoster">From scoreboard'+['red','blue'].map(side=>
      '<div class="line">'+dot(side)+escapeText(banner[side].join(' · '))+'</div>').join('')+'</div>'
    }
    const suggested=readyBumpers();
    if(suggested.length>1)html+='<button class="wide small" id="addSuggested">Add '+suggested.length+' matched bumpers</button>'+
      '<div class="note">'+suggested.map(g=>dot(g.side)+g.team).join(' &nbsp; ')+'</div>';
    if(guesses.length)html+='<p>Tap a dashed box, its label or a button below. Check the number and alliance before accepting.</p><div class="actions" style="flex-wrap:wrap">'+guesses.map((g,i)=>'<button class="small" data-guess="'+i+'">'+dot(g.side)+'#'+(i+1)+(g.team?' · '+g.team+'?':'')+'</button>').join('')+'<button class="minor" id="clearG">Hide</button></div>';
   }
   if(a.robots.length<6)html+='<button id="addRobot" class="wide">＋ Add robot</button>';
   if(!cams.every(valid))html+='<div class="note">Finish setup for '+cams.map((o,i)=>valid(o)?'':'View '+(i+1)).filter(Boolean).join(', ')+'.</div>';
 }
 $('setup').innerHTML=html+toolPanel(a,res);fieldActions(view());bindTools();
 $('setup').querySelectorAll('button,input,select').forEach(b=>b.disabled=busy||b.disabled);
 $('process').hidden=busy;$('running').hidden=!busy;
 const fitting=cams.some(o=>o.scanning==='corners');
 $('run').disabled=!cams.every(valid)||!!mark||fitting;$('run').textContent=fitting?'Aligning field…':output?'Analyze again':'Analyze match';
 if($('sync'))$('sync').onclick=()=>{
   if(a.robots.length&&!confirm('Changing the start clears this view’s bumper positions. Continue?'))return;
   v.pause();a.start=v.currentTime;guesses=[];a.robots=[];mark=null;
   const o=view();clearFit(o);o.manual={};a.hubs={};o.req=null;o.scanning=false;
   o.banner=null;o.reading=false;render();firstLook(o)
 };
 if($('jumpStart'))$('jumpStart').onclick=()=>v.currentTime=a.start;
 if($('length'))$('length').onchange=()=>{a.length=Math.min(14400,Math.max(1,+$('length').value));$('length').value=a.length};
 if($('unmark'))$('unmark').onclick=()=>{mark=null;render()};
 if($('suggest'))$('suggest').onclick=()=>suggest();
 if($('addSuggested'))$('addSuggested').onclick=addSuggested;
 if($('clearG'))$('clearG').onclick=()=>{guesses=[];render()};
 document.querySelectorAll('[data-guess]').forEach(b=>b.onclick=()=>robotForm(undefined,guesses[+b.dataset.guess]));
 if($('addRobot'))$('addRobot').onclick=()=>robotForm();
 document.querySelectorAll('[data-hub]').forEach(b=>b.onclick=()=>begin({type:'hub',side:b.dataset.hub}));
 document.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>robotForm(+b.dataset.edit));
 if(output){
   $('tracksCsv').onclick=()=>csv('tracks',output.views.flatMap((view,i)=>Object.entries(view.tracks).flatMap(([team,track])=>track.map(row=>trackRow(i,team,row)))));
   $('recal').onclick=()=>{if(confirmClear()){invalidate();v.currentTime=conf().start;render()}};
   $('openLog').onclick=()=>nav('log');$('manual').onclick=()=>editShot(-1);
   if($('checkOther'))$('checkOther').onclick=()=>focusShot(otherFlights[0],true);
 }
 $('csv').disabled=$('eventsCsv').disabled=$('rawCsv').disabled=!output;
 $('logN').textContent=events.length;
 $('timing').textContent=output?output.views.reduce((a,b)=>a+b.seconds,0).toFixed(1)+' s processing · '+output.views.reduce((a,b)=>a+b.frames,0)+' frames':'';
 $('stats').innerHTML='<table><thead><tr><th>Team</th><th>Attempts</th><th>Made</th><th>Missed</th><th>Unknown</th><th title="Fastest uninterrupted burst of at least half a second">Burst BPS</th><th title="Most launches in any one-second window">Peak 1 s</th><th>Made / attempts</th><th>Review</th></tr></thead><tbody>'+rows().map(r=>'<tr><td>'+dot(r.side)+'<b>'+r.team+'</b></td>'+[r.attempts,r.made,r.miss,r.unknown,r.burst_bps,r.peak_bps,r.rate,r.review].map(n=>'<td>'+(output?n:'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
 mobileSummary();shareState();flightPanel();paint()
}
function rows(){return teams().map(r=>{
 const items=events.filter(e=>e.team===r.team),sum=s=>items.filter(e=>e.result===s).length;
 return {team:r.team,side:r.side,attempts:items.length,burst_bps:burstBps(items),peak_bps:peakBps(items),made:sum('made'),miss:sum('miss'),unknown:sum('unknown'),rate:items.length?percent(sum('made')/items.length):'—',review:items.filter(e=>e.review).length}
})}
function drawLog(){
 const html=events.map((e,i)=>{
  if(($('filter').value&&$('filter').value!==e.team)||($('flagged').checked&&!e.review))return '';
  return '<tr><td><button data-go="'+i+'">▶ &nbsp;'+fmt(e.time)+'</button></td><td>'+dot(teams().find(r=>r.team===e.team).side)+e.team+'</td><td class="'+(e.result==='made'?'ok':e.result==='unknown'?'warn':'')+'">'+names[e.result]+'</td><td>'+e.views.map(n=>n+1).join(', ')+'</td><td class="muted">'+(e.review?'<span class="warn">Review · </span>':'')+escapeText(e.reason)+'</td><td><button data-fix="'+i+'">Edit</button></td></tr>'
 }).join('');
 $('entries').innerHTML=html?'<table><thead><tr><th>Launch</th><th>Team</th><th>Result</th><th>Views</th><th>Evidence</th><th></th></tr></thead><tbody>'+html+'</tbody></table>':'<div class="empty">'+(output?'No shots match these filters.':'Analyze a match to see its shots.')+'</div>';
 document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>{
  focusShot(events[+b.dataset.go],true)
 });
 document.querySelectorAll('[data-fix]').forEach(b=>b.onclick=()=>editShot(+b.dataset.fix))
}
$('filter').onchange=$('flagged').onchange=drawLog;
function editShot(i,candidate=null){
 v.pause();let e=events[i]||candidate||{team:conf().robots[0].team,time:Math.max(0,time()).toFixed(3),result:'unknown',camera:current,views:[current]};
 modal(i<0?'Add shot':'Review shot','<form id="shotForm"><label>Team<select id="who">'+teams().map(r=>'<option>'+r.team+'</option>').join('')+'</select></label><label>Launch (seconds)<input id="when" type="number" min="0" step=".001" required max="'+Math.max(...output.views.map(q=>q.duration))+'" value="'+e.time+'"></label><label>Outcome<select id="outcome"><option value="made">Made</option><option value="miss">Miss</option><option value="unknown">Unknown</option></select></label><div class="actions">'+(i>=0?'<button type="button" class="danger" id="deleteShot">Delete shot</button>':'')+'<button class="bright">Save shot</button></div></form>');
 $('who').value=e.team;$('outcome').value=e.result;
 function done(){events.sort((a,b)=>a.time-b.time);$('dialog').close();render();drawLog();changedReview()}
 if(i>=0)$('deleteShot').onclick=()=>{events.splice(i,1);done()};
 $('shotForm').onsubmit=ev=>{ev.preventDefault();Object.assign(e,{team:$('who').value,result:$('outcome').value,time:+$('when').value,review:$('outcome').value==='unknown',reason:'Manual review'});if(i<0)events.push(e);done()}
}
function csv(name,records){
 if(!records.length)return message('No rows to export.');
 const field=x=>'"'+((typeof x==='string'&&/^\s*[=+@-]/.test(x)?"'":'')+String(x)).replaceAll('"','""')+'"';
 let text=[Object.keys(records[0]),...records.map(o=>Object.values(o))].map(row=>row.map(field).join(',')).join('\r\n');
 const a=document.createElement('a');a.download='ArcScout-'+(demo?'demo-':'')+name+'.csv';a.href=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
$('csv').onclick=()=>csv('teams',rows());
$('eventsCsv').onclick=()=>csv('shots',events.map(e=>({team:e.team,time:e.time,result:e.result,views:e.views.map(n=>n+1).join(' / '),review:e.review,evidence:e.reason})));
$('rawCsv').onclick=()=>{if(output)csv('predictions',output.events.map(({team,time,result})=>({team,time,result})))};
function metric(pred,ref){
 // Within one team, earliest eligible pair maximizes 1:1 temporal matches for a fixed tolerance.
 let tp=0;
 for(const team of new Set(ref.map(r=>r.team))){
  const times=a=>a.filter(r=>r.team===team).map(r=>r.time).sort((a,b)=>a-b);
  const a=times(pred),b=times(ref);let i=0,j=0;
  while(i<a.length&&j<b.length){if(Math.abs(a[i]-b[j])<=Number($('tolerance').value)+.000001){tp++;i++;j++}else if(a[i]<b[j])i++;else j++}
 }
 return {tp,fp:pred.length-tp,fn:ref.length-tp,f1:(pred.length+ref.length)?2*tp/(pred.length+ref.length):null}
}
function compare(){
 const pane=$('metrics');
 try{
  if(!output)throw Error('Run the video analysis first.');
  const rows=$('truth').value.trim().replace(/^\uFEFF/,'').split(/\r?\n/).map(s=>s.replaceAll('"','').split(',').map(f=>f.trim()));
  if(rows[0][0].toLowerCase()==='team')rows.shift();
  if(!rows.length)throw Error('Add labeled shots before comparing.');
  const ref=rows.map(([team,t,result],i)=>{
   if(!/^\d{1,5}$/.test(team)||!t||!Number.isFinite(+t)||+t<0||!['made','miss','unknown'].includes(result))throw Error('Check reference shot '+(i+1)+'. Use team, seconds, then made, miss or unknown.');
   return {team,time:+t,result}
  });
  const pred=output.events,made=a=>a.filter(e=>e.result==='made'),a=metric(pred,ref),b=metric(made(pred),made(ref));
  const score=(obj,name)=>'<div class="between"><div><b>'+name+'</b><p>'+obj.tp+' matched · '+obj.fp+' extra · '+obj.fn+' missed</p></div><div class="stat '+(obj.f1>=.8?'ok':'warn')+'">'+(obj.f1===null?'N/A':percent(obj.f1))+'</div></div>';
  const complete=!ref.some(e=>e.result==='unknown');
  const rate=m=>m.f1===null?'—':percent(m.f1);
  const byTeam=[...new Set([...ref,...pred].map(e=>e.team))].sort((u,v)=>u-v).map(team=>{
   const p=pred.filter(e=>e.team===team),r=ref.filter(e=>e.team===team);
   const known=r.length&&!r.some(e=>e.result==='unknown');
   return '<tr><td>'+team+'</td><td>'+rate(metric(p,r))+'</td><td>'+(known?rate(metric(made(p),made(r))):'—')+'</td></tr>'
  }).join('');
  const goal=complete&&a.f1>=.8&&b.f1>=.8&&made(ref).length;
  pane.innerHTML='<h3>'+(demo?'Synthetic practice test':'Reference comparison')+'</h3>'+score(a,'Attempts F1')+
   (complete?score(b,'Made shots F1'):'<p>Made shots F1 unavailable. Some reference outcomes are unknown.</p>')+
   '<p><b>'+(goal?'80% target met on this sample.':'80% target not established.')+'</b></p>'+
   '<div class="accuracyTeams"><table><thead><tr><th>Team</th><th>Attempts F1</th><th>Made F1</th></tr></thead><tbody>'+byTeam+'</tbody></table></div>'+
   '<p>F1 balances precision and recall. A wrong team can cause both an extra prediction and a missed shot. A predicted unknown counts only as an attempt.</p><p>'+
   (demo?'Generated clips are a software check. Competition accuracy remains unverified.':'Use representative matches from several venues and angles. Label all tracked teams independently before comparing.')+'</p>'
 }catch(e){pane.textContent=e.message}
}
$('check').onclick=compare;
$('openTruth').onclick=()=>$('refFile').click();
$('refFile').onchange=async()=>{if($('refFile').files.length){$('truth').value=await $('refFile').files[0].text();compare()}$('refFile').value=''};
$('truth').oninput=()=>{$('metrics').textContent='Select Compare to update the results.'};
document.addEventListener('keydown',e=>{
 if(!cams.length||$('dialog').open||$('desk').hidden||['INPUT','SELECT','TEXTAREA','BUTTON'].includes(e.target.tagName))return;
 if(e.code==='Space'){e.preventDefault();$('play').click()}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();stepFrame(e.key==='ArrowLeft'?-1:1)}
 if(e.key==='Escape'){drag=null;mark=null;resetZoom();render()}
});
const corners=['near left','near right','far right','far left'];
function startPage(){
 if(location.hostname!=='127.0.0.1'&&location.hostname!=='localhost'){
   $('source').textContent='PHONE SESSION  /  PC CONNECTED';
   document.querySelector('#drop .muted').textContent='Your PC processes the video. Keep this page open during transfer.';
   document.querySelector('footer span').textContent='ArcScout / Home network session';
 }
 invalidate();$('reset').hidden=true;$('eventsCsv').disabled=true;
 $('choose').onclick=()=>$('import').click();
 const zone=$('drop');
 zone.ondragover=e=>{e.preventDefault();zone.classList.add('over')};
 zone.ondragleave=()=>zone.classList.remove('over');
 zone.ondrop=e=>{e.preventDefault();zone.classList.remove('over');append=false;$('files').files=e.dataTransfer.files;$('files').onchange()};
 $('tolerance').onchange=()=>{if(output&&$('truth').value.trim())compare()}
}
function burstBps(shots){
 // Estimate the cadence of each sustained burst using all of its launch times.
 // A single late frame then has less effect than it does on a one-second count.
 let peak=0,i=0;
 while(i<shots.length){
  let j=i+1;
  while(j<shots.length && shots[j].time-shots[j-1].time<=.4)j++;
  if(j-i>=4 && shots[j-1].time-shots[i].time>=.5){
   const mid=(i+j-1)/2;
   let num=0,den=0;
   for(let k=i;k<j;k++){num+=(k-mid)*(shots[k].time-shots[i].time);den+=(k-mid)**2}
   if(num>0)peak=Math.max(peak,den/num)
  }
  i=j
 }
 return peak?+peak.toFixed(1):'—'
}
function peakBps(shots){
 let peak=0,j=0;
 for(let i=0;i<shots.length;i++){
   while(j<i&&shots[i].time-shots[j].time>=.99999)j++;
   peak=Math.max(peak,i-j+1)
 }
 return peak
}
function rateAt(team,t){
 let n=0;
 for(const e of events)if(e.team===team&&e.time<=t+.000001&&e.time>t-1+.000001)n++;
 return n
}
function groundPosition(view,x,y){
 const H=view.fit?.ground;
 if(!H)return {field_x_m:'',field_y_m:''};
 if(view.fit.lens){
   const [f,k,aspect]=view.fit.lens,dx=x-.5,dy=y-.5;
   const rad=k*(dx*dx+dy*dy*aspect*aspect)/(f*f);
   let m=1;
   for(let i=0;i<10;i++){
     if(1+3*rad*m*m<.05)return {field_x_m:'',field_y_m:''};
     m-=(m+rad*m*m*m-1)/(1+3*rad*m*m)
   }
   x=.5+m*dx;y=.5+m*dy
 }
 const q=H.map(r=>r[0]*x+r[1]*y+r[2]);
 return Math.abs(q[2])<1e-5?{field_x_m:'',field_y_m:''}:{field_x_m:(q[0]/q[2]).toFixed(3),field_y_m:(q[1]/q[2]).toFixed(3)}
}
function trackRow(i,team,[time,x,y,w,h,quality]){
 const pos=quality>0?groundPosition(cams[i],x,y):{field_x_m:'',field_y_m:''};
 const mv=output.views[i].motion;
 if(mv?.length){
   const [,a,b,tx,ty]=nearest(mv,time),[width,height]=output.views[i].dimensions,aspect=cams[i].aspect||width/height;
   [x,y,w,h]=[a*x-b*y/aspect+tx,b*x*aspect+a*y+ty,Math.abs(a)*w+Math.abs(b)*h/aspect,Math.abs(b)*w*aspect+Math.abs(a)*h]
 }
 return {view:i+1,team,time,x,y,w,h,quality,...pos}
}
function fieldPanel(o){
 const fit=o.fit,select=mark?.type==='corners';
 const source=fit?.method==='landmarks'?Number(fit.keypoints)+' field points'+(fit.used.length?' + '+fit.used.length+' tags':'')+(fit.lens?' · lens corrected':''):fit?.method==='tags'?(fit.used?.length||o.marks.length)+' of '+o.marks.length+' tags':'Four corners';
 return '<div class="reg"><div class="between"><div class="sub">Field alignment</div><select id="layout" aria-label="Field type"><option value="welded">Welded</option><option value="andymark">AndyMark</option></select></div>'+
 '<div class="pair"><button id="scan" title="Scan AprilTags and field landmarks" '+(o.scanning?'disabled':'')+'>'+(o.scanning===true?'Scanning…':'Scan field')+'</button><button id="corners">'+(o.scanning==='corners'?'Aligning…':'Four corners')+'</button></div>'+
 (select?'<label>Left alliance wall<select id="leftWall"><option value="blue">Blue</option><option value="red">Red</option></select></label><div class="cornerStep">Click the '+corners[mark.points.length]+' carpet corner ('+(mark.points.length+1)+'/4).</div><button class="minor" id="undo">Undo</button> <button class="minor" id="quitCorners">Cancel</button>':'')+
 (fit?'<div class="note"><strong>'+source+' · '+fit.error+' px fit error</strong><br>'+(fit.local?'Local HUB only. ':fit.partial?'Mark the opposite HUB by hand. ':'')+(fit.method==='landmarks'?'Estimated from field features. ':'')+'Check the upper opening. Redraw any that are off.</div>'+(fit.anchors?.length?'<label><input type="checkbox" id="showPoints" '+(o.showPoints?'checked':'')+'> Show field points</label>':'')+'<button id="clearFit" class="minor">Clear alignment</button>':'')+
 (o.hint?'<div class="note">'+escapeText(o.hint)+'</div>':'')+
 '<label><input type="checkbox" id="steady" '+(o.config.steady?'checked':'')+'> Correct small camera movements</label></div>'
}
function clearFit(o){
 for(const k of Object.keys(o.fit?.hubs||{}))if(!o.manual?.[k])delete o.config.hubs[k];
 delete o.config.throats;
 o.fit=null;o.hint='';o.marks=[]
}
function acceptFit(o,fit,marks=[]){
 clearFit(o);o.fit=fit;o.marks=marks;
 for(const [k,box] of Object.entries(fit.hubs))if(!o.manual?.[k])o.config.hubs[k]=box;
 o.config.throats=Object.fromEntries(Object.entries(fit.throats||{}).filter(([k])=>!o.manual?.[k]));
 if(!Object.keys(fit.hubs).length)o.hint='No complete rim projected. Mark HUB openings by hand.'
}
async function scanFrame(){
 const o=view();if(!o||demo||busy||output||o.scanning||v.readyState<2)return;
 const req=Symbol();o.req=req;o.scanning=true;o.hint='';o.tried=true;render();
 try{
  const temp=document.createElement('canvas');temp.width=Math.min(v.videoWidth,4096);temp.height=Math.round(temp.width/v.videoWidth*v.videoHeight);
  temp.getContext('2d').drawImage(v,0,0,temp.width,temp.height);
  const blob=await new Promise(ok=>temp.toBlob(ok,'image/jpeg',.98));
  const result=await post('scan/'+(o.layout||'welded'),blob);
  if(req!==o.req||output||busy)return;
  if(result.fit)acceptFit(o,result.fit,result.marks);
  else{
   if(!o.fit)o.marks=result.marks;
   o.hint=result.marks.length+' tags found. '+result.notice
  }
 }catch(e){if(req===o.req)o.hint=e.message}
 finally{if(o.req===req){o.scanning=false;if(o===view())render()}}
}
async function cornerClick(pt){
 const o=view(),m=mark;
 m.points.push(pt);
 if(m.points.length<4){render();return}
 const data={points:m.points,w:can.width,h:can.height,left:o.left||'blue',layout:o.layout||'welded'};
 const req=Symbol();o.req=req;o.scanning='corners';o.hint='';mark=null;render();
 try{
  const fit=await post('corners',JSON.stringify(data));
  if(req===o.req&&!busy&&!output){acceptFit(o,fit);if(o===view())message()}
 }catch(e){if(o.req===req)o.hint=e.message}
 finally{if(o.req===req){o.scanning=false;if(cams.includes(o))render()}}
}
function fieldActions(o){
 if(!$('layout'))return;
 $('layout').value=o.layout||'welded';
 $('layout').onchange=e=>{o.layout=e.target.value;clearFit(o);o.req=null;o.scanning=false;mark=null;scanFrame();render()};
 $('steady').onchange=e=>o.config.steady=e.target.checked;
 if($('showPoints'))$('showPoints').onchange=e=>{o.showPoints=e.target.checked;paint()};
 $('scan').onclick=()=>{mark=null;v.pause();scanFrame()};
 $('corners').onclick=()=>{o.req=null;o.scanning=false;begin({type:'corners',points:[]})};
 if($('leftWall')){
  $('leftWall').value=o.left||'blue';$('leftWall').onchange=e=>o.left=e.target.value;
  $('undo').onclick=()=>{mark.points.pop();render()};$('quitCorners').onclick=()=>{mark=null;render()}
 }
 if($('clearFit'))$('clearFit').onclick=()=>{o.req=null;o.scanning=false;clearFit(o);render()}
}
function drawRegistration(o,W,H,s){
 const line=(ps,color,closed=false,fill=false)=>{
  c.save();c.strokeStyle=color;c.lineWidth=2*s;c.beginPath();
  ps.forEach(([x,y])=>c.lineTo(x*W,y*H));if(closed)c.closePath();
  if(fill){c.globalAlpha=.15;c.fillStyle=color;c.fill();c.globalAlpha=1}
  c.stroke();c.restore()
 };
 c.save();
 if(o.fit){
  c.setLineDash([10*s,7*s]);for(const a of o.fit.lines)line(a,'#adffdbbb');c.setLineDash([]);
  if(o.showPoints&&!output)for(const [x,y] of o.fit.anchors||[]){
    c.beginPath();c.arc(x*W,y*H,4.5*s,0,2*Math.PI);
    c.lineWidth=2*s;c.strokeStyle='#091914';c.fillStyle='#c4fa68';c.fill();c.stroke()
  }
  for(const [side,ps] of Object.entries(o.fit.rims)){
   if(o.manual?.[side])continue;
   const color=side==='red'?'#ff7380':'#88c6ff';
   const point=o.fit.throats?.[side];
   if(point){
     const lower=ps.map(([x,y])=>[point[0]+(x-ps.reduce((s,v)=>s+v[0],0)/6)*.58,point[1]+(y-ps.reduce((s,v)=>s+v[1],0)/6)*.58]);
     c.save();c.globalAlpha=.55;c.setLineDash([4*s,5*s]);line(lower,color,true);
     for(const i of [0,3])line([ps[i],lower[i]],color);c.restore()
   }
   line(ps,color,true,true)
  }
 }
 for(const tag of o.marks||[]){
   const color=o.fit?.used?.length&&!o.fit.used.includes(tag.id)?'#ffc368':'#c4fa68';
   line(tag.box,color,true);c.fillStyle=color;c.font='bold '+14*s+'px Segoe UI';
  c.fillText(tag.id,tag.box[0][0]*W,tag.box[0][1]*H-4*s)
 }
 if(mark?.type==='corners'){
  line(mark.points,'#c4fa68');
  for(const [x,y] of mark.points){c.fillStyle='#c4fa68';c.beginPath();c.arc(x*W,y*H,6*s,0,2*Math.PI);c.fill()}
 }
 c.restore()
}
startPage();


'use strict';
let activeFlights=[],otherFlights=[];
let autoFrame=matchMedia('(max-width:850px)').matches,lastFramed=null,framed=false;
function frameFlight(f){
 // Bound the observations in the original camera, including the visible
 // bumper at launch so a viewer can verify who actually fired the ball.
 const data=output.views[current],[W,H]=data.dimensions;
 let l=1,r=0,top=1,bottom=0;
 function include([t,x,y],w=0,h=0){
  if(data.motion?.length){
   const [,a,b,tx,ty]=nearest(data.motion,t);
   [x,y]=[a*x-b*y*H/W+tx,b*x*W/H+a*y+ty]
  }
  l=Math.min(l,x-w/2);r=Math.max(r,x+w/2);
  top=Math.min(top,y-h/2);bottom=Math.max(bottom,y+h/2)
 }
 f.path.forEach(p=>include(p));
 const track=data.tracks[f.team];
 if(track?.length){const p=nearest(track,f.time);include(p,p[3],p[4])}
 if(f.bumper){
  const [x,y,w]=f.bumper;include([f.time,x,y],w,.35*w*W/H)
 }
 const scale=Math.min(8,1/(1.18*(r-l)+.028),1/(1.18*(bottom-top)+.045));
 resetZoom();
 if(scale<1.12)return;
 const origin=center=>Math.max(0,Math.min(1,(scale*center-.5)/(scale-1)));
 const el=can.parentElement;
 el.style.transformOrigin=100*origin((l+r)/2)+'% '+100*origin((top+bottom)/2)+'%';
 el.style.transform='scale('+scale+')';
 framed=magnified=true;
 $('zoom').textContent='Fit';$('zoom').setAttribute('aria-pressed','true')
}
$('frameShot').onclick=()=>{
 autoFrame=!autoFrame;lastFramed=null;
 if(!autoFrame)resetZoom();
 flightPanel();paint()
};
function prepareFlights(data){
 activeFlights=[];otherFlights=[];
 if(!data)return;
 const restored=new Set();
 for(const e of events){
  const f=flightFor(e);
  if(f)activeFlights.push(f);
  if(e.other!=null&&current===e.camera)restored.add(e.other)
 }
 activeFlights.sort((a,b)=>a.time-b.time);
 (data.otherShooters||[]).forEach((f,i)=>{
  if(!restored.has(i))otherFlights.push({team:f.team,time:f.time,result:'unknown',camera:current,views:[current],other:i})
 });
 if(focusedShot?.other!=null&&!events.includes(focusedShot)){
  focusedShot=otherFlights.find(e=>e.camera===focusedShot.camera&&e.other===focusedShot.other)||null
 }
}
// A reviewed event keeps a stable reference into the original prediction.
// The original includes one camera-local flight index for each matching view.
function flightFor(e,camera=current){
 if(e?.other!=null)return e.camera===camera?output?.views[camera].otherShooters?.[e.other]:null;
 const original=output?.events[e?.prediction];
 const match=original?.flights?.find(([i])=>i===camera);
 return match?output.views[camera].events[match[1]]:null
}
function goToFlight(t){
 v.pause();
 v.currentTime=Math.min(v.duration,Math.max(0,conf().start+t+.0002));
 paint()
}
function neighbor(step){
 if(!focusedShot)return null;
 let i=events.indexOf(focusedShot);
 if(i<0)return otherFlights[otherFlights.indexOf(focusedShot)+step]||null;
 while((i+=step)>=0&&i<events.length){
  const e=events[i];
  if((!$('flagged').checked||e.review)&&(!$('filter').value||e.team===$('filter').value))return e
 }
 return null
}
function focusShot(e,fromLog=false,stay=false){
 if(!e||!output)return;
 v.pause();nav('desk');focusedShot=e;
 $('show').checked=$('paths').checked=true;
 $('speed').value='.5';v.playbackRate=.5;
 const camera=fromLog||!e.views.includes(current)?e.camera:current;
 const start=Math.max(0,(flightFor(e,camera)?.time??e.time)-.16);
 if(current!==camera)switchView(camera,start);
 else if(!stay&&Number.isFinite(v.duration))goToFlight(start);
 flightPanel();paint();
 if(fromLog)can.closest('.screen').scrollIntoView({block:'start',behavior:'smooth'})
}
function flightPanel(){
 const i=events.indexOf(focusedShot);
 const alt=otherFlights.indexOf(focusedShot);
 if((i<0&&alt<0)||!output)focusedShot=null;
 $('flightPanel').hidden=!focusedShot;
 const f=focusedShot&&flightFor(focusedShot);
 $('frameShot').hidden=!f;
 $('frameShot').setAttribute('aria-pressed',String(autoFrame));
 if(f!==lastFramed){
  lastFramed=f;
  if(f&&autoFrame)frameFlight(f);
  else if(framed)resetZoom()
 }
 if(!focusedShot)return;
 $('flightTitle').textContent='Shot '+(i+1)+' · '+focusedShot.team+' · '+names[focusedShot.result]+' · '+focusedShot.time.toFixed(3)+' s';
 $('flightNote').textContent=f?'View '+(current+1)+' · '+f.reason:
   focusedShot.prediction==null?'Manually added shot':'No flight tracked here. Try view '+(focusedShot.camera+1)+'.';
 $('editFlight').textContent=alt>=0?'Add':'Edit';
 if(alt>=0){
  $('flightTitle').textContent='Excluded '+(alt+1)+' / '+otherFlights.length+' · '+focusedShot.time.toFixed(3)+' s';
  const matching=events.some(e=>e.team===focusedShot.team&&Math.abs(e.time-focusedShot.time)<.05);
  $('flightNote').textContent='Possible other shooter near '+focusedShot.team+'. '+(matching?'Check for a duplicate in the log before adding.':'Add only if you can identify the shooter.')
 }
 $('atEnd').disabled=!f;
 $('prevShot').disabled=!neighbor(-1);$('nextShot').disabled=!neighbor(1)
}
function drawSelectedFlight(t,W,H,s){
 const shot=flightFor(focusedShot);
 if(!shot||t<shot.time-.4||t>shot.end+.55||!shot.path.length)return;
 const points=shot.path;
 c.save();c.lineCap='round';c.lineJoin='round';
 if(shot.bumper&&Math.abs(t-shot.time)<.15){
  const [x,y,w]=shot.bumper;
  c.setLineDash([5*s,4*s]);c.strokeStyle='#ffae68';c.lineWidth=3*s;
  c.strokeRect(W*(x-w/2),H*y-.16*w*W,w*W,w*W*.32)
 }
 // Join only directly supported samples. Gaps are visible as dashed sections.
 for(const dashed of [false,true]){
  c.setLineDash(dashed?[3*s,6*s]:[]);
  c.beginPath();
  for(let i=1;i<points.length;i++){
   const a=points[i-1],b=points[i];
   if((b[0]-a[0]>Math.max(.060,1.6/frameRate()))!==dashed)continue;
   c.moveTo(a[1]*W,a[2]*H);c.lineTo(b[1]*W,b[2]*H)
  }
  c.lineWidth=6*s;c.strokeStyle='#141006ca';c.stroke();
  c.lineWidth=3*s;c.strokeStyle='#ffea6e';c.stroke()
 }
 c.setLineDash([]);
 const p=nearest(points,t);
 if(Math.abs(p[0]-t)<Math.max(.023,.65/frameRate())){
  c.beginPath();c.arc(p[1]*W,p[2]*H,13*s,0,2*Math.PI);
  c.strokeStyle='#141006';c.lineWidth=6*s;c.stroke();
  c.strokeStyle='white';c.lineWidth=3*s;c.stroke()
 }
 c.restore()
}
function pickFlight([x,y]){
 const data=output.views[current],w=can.getBoundingClientRect().width;
 const t=time(),ratio=can.height/can.width;
 if(data.motion?.length){
  // Undo the transform that maps stabilized tracks onto the original video.
  const [,a,b,tx,ty]=nearest(data.motion,t),k=a*a+b*b;
  if(k<1e-8)return;
  [x,y]=[(a*(x-tx)+b*(y-ty)*ratio)/k,(-b*(x-tx)/ratio+a*(y-ty))/k]
 }
 let selected=null,closest=18/Math.max(1,w);
 for(const e of events){
  const f=flightFor(e);
  if(!f||t<f.time-.001||t>f.end+.22)continue;
  for(let j=f.path.length-1;j>=0;j--){
   const [u,a,b]=f.path[j];
   if(t-u>.33)break;
   if(u>t+.001)continue;
   const dist=Math.hypot(x-a,(y-b)*ratio)+.018*(t-u);
   if(dist<closest){closest=dist;selected=e}
  }
 }
 if(selected)focusShot(selected,false,true)
}
$('unfocus').onclick=()=>{focusedShot=null;flightPanel();paint()};
$('prevShot').onclick=()=>focusShot(neighbor(-1));
$('nextShot').onclick=()=>focusShot(neighbor(1));
$('atLaunch').onclick=()=>{if(focusedShot)goToFlight(flightFor(focusedShot)?.path[0][0]??focusedShot.time)};
$('atEnd').onclick=()=>{const f=flightFor(focusedShot);if(f)goToFlight(f.path.at(-1)[0])};
$('editFlight').onclick=()=>{if(focusedShot)editShot(events.indexOf(focusedShot),focusedShot)};


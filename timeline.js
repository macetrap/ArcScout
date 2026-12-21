'use strict';
// Loss times use the same synchronized seconds as the shot log. The seek bar
// spans the original file, including any footage before and after analysis.
let gapView=null,gapList=[],gapIndex=-1,gapSpan=0,gapGroups=[],gapActive=[],gapTitle='';
function gapLabel(g){
 const t=conf().start;
 return g.team+' · '+fmt(t+g.start)+' – '+fmt(t+g.end)
}
function showGaps(res){
 const span=Number.isFinite(v.duration)?v.duration:0;
 const changed=gapView!==res;
 if(changed){gapView=res;gapIndex=-1;gapList=res?.losses||[];gapActive=[]}
 const hidden=!gapList.length||!span;
 $('lossPanel').hidden=hidden||!!mark||busy;
 $('lossTicks').hidden=hidden;
 if(hidden){gapSpan=0;return}
 if(!changed&&gapSpan===span){updateGapTime(time());return}
 gapSpan=span;
 const ticks=$('lossTicks'),sel=$('gapChoice');
 ticks.replaceChildren();sel.replaceChildren(new Option('Choose a tracking gap',''));
 gapTitle=gapList.length+' tracking gap'+(gapList.length===1?'':'s')+' · View '+(current+1);
 $('lossCaption').textContent=gapTitle;
 const groups=new Map();
 // Place separate onset markers and duration bars. A picker on the same row
 // as the arrows provides large touch targets even for overlapping gaps.
 const lanes=[];
 gapList.forEach((g,i)=>{
  if(!groups.has(g.team))groups.set(g.team,[]);
  groups.get(g.team).push(i);
  const b=document.createElement('button');
  b.type='button';b.className='lossTick'+(g.lost?'':' weak');
  const start=(conf().start+g.start)/span,end=(conf().start+g.end)/span;
  b.style.left=Math.max(0,Math.min(100,start*100))+'%';
  b.style.width=Math.max(0,(Math.min(end,1)-start)*100)+'%';
  let line=lanes.findIndex(x=>x<=start-.003);
  if(line<0)line=lanes.length;
  lanes[line]=end;
  b.style.setProperty('--row',String(line%6));
  b.title=gapLabel(g)+(g.lost?' · Tracking lost':' · Low confidence');
  b.setAttribute('aria-label',b.title);
  b.dataset.gap=String(i);b.onclick=()=>jumpGap(i);
  ticks.appendChild(b);
  sel.add(new Option(g.team+' · '+fmt(conf().start+g.start)+(g.lost?'':' · weak'),String(i)))
 });
 gapGroups=[...groups.values()];gapActive=[];
 ticks.style.setProperty('--lanes',String(Math.min(6,Math.max(3,lanes.length))));
 gapControls();updateGapTime(time())
}
function gapControls(){
 const g=gapList[gapIndex];
 $('gapChoice').value=g?String(gapIndex):'';
 $('gapPrev').disabled=gapIndex===0;
 $('gapNext').disabled=gapIndex===gapList.length-1;
 $('gapMark').hidden=!g;
 $('gapTimes').hidden=!g;
 if(g){
   $('gapOnset').textContent='Start '+fmt(conf().start+g.start);
   $('gapReturn').hidden=!g.regained;
   $('gapReturn').textContent='Resumed '+fmt(conf().start+g.end)
 }
 $('gapHint').textContent=!g?'Tap an amber marker or choose a team and time.':
   g.team+(g.lost?' lost for ':' low confidence for ')+(g.end-g.start).toFixed(2)+' s. '+
   (g.confirmedBy==='number'?'Found again by team number.':
    g.confirmedBy==='appearance'?'Found again by bumper appearance.':
    g.regained?'':'Still missing at the end of analysis.')+
   ' Pause on a clear bumper to mark it.';
 const markers=$('lossTicks').children;
 for(let i=0;i<markers.length;i++)markers[i].classList.toggle('selected',i===gapIndex)
}
function updateGapTime(t){
 if(!gapList.length||!gapSpan)return;
 // Search per team so the end of a short gap cannot hide a longer one.
 const active=[];
 for(const group of gapGroups){
  let lo=0,hi=group.length;
  while(lo<hi){const i=(lo+hi)>>1;if(gapList[group[i]].start<=t+.0005)lo=i+1;else hi=i}
  if(lo&&t+.0005<gapList[group[lo-1]].end)active.push(group[lo-1])
 }
 if(gapActive.length!==active.length||gapActive.some((x,i)=>x!==active[i])){
   const markers=$('lossTicks').children;
   for(const j of gapActive)markers[j]?.classList.remove('current');
   for(const j of active)markers[j]?.classList.add('current');
   gapActive=active;
   $('lossCaption').textContent=active.length?'Tracking gap · '+active.map(i=>gapList[i].team).join(', '):gapTitle
 }
 const g=gapList[gapIndex];
 if(g)$('gapMark').disabled=busy||!!mark||t<g.start-.0005||t>=gapView.duration||t>=conf().length
}
function jumpGap(i,returning=false){
 const g=gapList[i];if(!g||busy||mark||!output)return;
 v.pause();focusedShot=null;flightPanel();resetZoom();
 gapIndex=i;
 const index=conf().robots.findIndex(r=>r.team===g.team);
 view().anchorIndex=index;
 if($('anchorTeam'))$('anchorTeam').value=String(index);
 gapControls();
 v.currentTime=Math.min(v.duration,conf().start+(returning&&g.regained?g.end:g.start)+.0002);
 paint()
}
$('gapChoice').onchange=()=>{
 const value=$('gapChoice').value;
 if(value===''){gapIndex=-1;gapControls()}else jumpGap(+value)
};
$('gapPrev').onclick=()=>jumpGap(gapIndex<0?gapList.length-1:gapIndex-1);
$('gapNext').onclick=()=>jumpGap(gapIndex+1);
$('gapOnset').onclick=()=>jumpGap(gapIndex);
$('gapReturn').onclick=()=>jumpGap(gapIndex,true);
$('lossTicks').onclick=e=>{
 if(e.target!==$('lossTicks')||!gapList.length)return;
 const r=e.currentTarget.getBoundingClientRect(),x=e.clientX-r.x,y=e.clientY-r.y;
 let closest=Infinity,choice=-1;
 for(const b of e.currentTarget.children){
  const d=Math.hypot(x-b.offsetLeft,y-b.offsetTop-5);
  if(d<closest){closest=d;choice=+b.dataset.gap}
 }
 if(choice!==-1&&closest<=24)jumpGap(choice)
};
$('gapMark').onclick=()=>{
 const g=gapList[gapIndex];if(!g||!output)return;
 const index=conf().robots.findIndex(r=>r.team===g.team);
 if(index<0)return;
 view().anchorIndex=index;
 begin({type:'anchor',index,team:g.team})
};
$('gapCsv').onclick=()=>csv('tracking-gaps',output.views.flatMap((view,i)=>(view.losses||[]).map(g=>({
 view:i+1,team:g.team,start:g.start,end:g.end,video_start:+(cams[i].config.start+g.start).toFixed(4),
 video_end:+(cams[i].config.start+g.end).toFixed(4),duration:+(g.end-g.start).toFixed(4),
 state:g.lost?'lost':'low confidence',reacquired:g.regained,minimum_quality:g.low,
 recovery_method:g.confirmedBy||(g.regained?'local':'')
}))));

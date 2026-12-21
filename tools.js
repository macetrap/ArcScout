'use strict';
// Drawing coordinates are fractions of the original, uncropped video. Scaling
// the video and canvas together keeps pointer coordinates valid during zoom.
let zoomPicking=false, magnified=false,manualZoom=3;
const onThisFrame=obj=>obj?.type==='sample'||obj?.type==='anchor';
const frameRate=()=>output?.views[current]?.sourceFPS||view()?.stepRate||30;
function stepFrame(direction){
 if(!cams.length||!Number.isFinite(v.duration))return;
 v.pause();const rate=frameRate();
 const frames=output?.views[current]?.observed;
 let next=v.currentTime+direction/rate;
 if(frames?.length&&Math.abs(rate*output.views[current].duration/frames.length-1)<.15){
   const t=time(),i=frameIndex(frames,t)+direction;
   if(i>=0&&i<frames.length&&Math.abs(frames[i][0]-t)<3/rate)next=conf().start+frames[i][0]+.0002
 }
 v.currentTime=Math.max(0,Math.min(v.duration,next));
}
function frameIndex(frames,t){
 let a=0,b=frames.length-1;
 while(a<b){let m=(a+b)>>1;if(frames[m][0]<t)a=m+1;else b=m}
 return a&&t-frames[a-1][0]<frames[a][0]-t?a-1:a;
}
function resetZoom(){
 const el=can.parentElement;
 el.style.transform=el.style.transformOrigin='';
 zoomPicking=magnified=framed=false;manualZoom=3;$('zoomMore').hidden=true;
 $('zoom').textContent='Zoom';$('zoom').setAttribute('aria-pressed','false')
}
function zoomAt(pt){
 const el=can.parentElement;
 el.style.transformOrigin=pt.map(q=>100*q+'%').join(' ');
 el.style.transform='scale('+manualZoom+')';
 zoomPicking=false;magnified=true;
 $('zoomMore').hidden=false;$('zoomMore').textContent='6×';
 $('zoomMore').setAttribute('aria-label','Zoom to 6×');
 $('zoom').textContent='Fit';render()
}
$('zoomMore').onclick=()=>{
 manualZoom=manualZoom===3?6:manualZoom===6?10:3;
 can.parentElement.style.transform='scale('+manualZoom+')';
 $('zoomMore').textContent=(manualZoom===3?6:manualZoom===6?10:3)+'×';
 $('zoomMore').setAttribute('aria-label','Zoom to '+$('zoomMore').textContent);paint()
};
$('zoom').onclick=()=>{
 if(framed)autoFrame=false;
 if(zoomPicking||magnified)resetZoom();
 else{v.pause();zoomPicking=true;$('zoom').textContent='Cancel';$('zoom').setAttribute('aria-pressed','true')}
 render()
};
$('stepRate').onchange=()=>{view().stepRate=+$('stepRate').value};
$('backFrame').onclick=()=>stepFrame(-1);
$('nextFrame').onclick=()=>stepFrame(1);
$('paths').onchange=$('showFuel').onchange=()=>{$('show').checked=true;paint()};
$('otherFuel').onchange=()=>{$('show').checked=$('showFuel').checked=true;paint()};
$('preview').onclick=previewFrame;
async function previewFrame(){
 if(!cams.length||busy||output||v.readyState<2||v.seeking)return;
 v.pause();message();$('show').checked=$('showFuel').checked=true;
 const o=view(),stamp=v.currentTime,key=Symbol(),{hubs,ballWidth,fuelColor}=conf();
 o.previewKey=key;o.checking=true;render();
 try{
  const temp=document.createElement('canvas');
  temp.width=Math.min(v.videoWidth,1920);temp.height=Math.round(temp.width*v.videoHeight/v.videoWidth);
  temp.getContext('2d').drawImage(v,0,0,temp.width,temp.height);
  const blob=await new Promise(ok=>temp.toBlob(ok,'image/jpeg',.97));
  const r=await fetch('fuel',{method:'POST',body:blob,headers:{'X-ArcScout':'1','X-Arc-Settings':JSON.stringify({hubs,ballWidth,fuelColor})}});
  const data=await r.json();
  if(!r.ok)throw Error(data.message||'Unable to check this frame.');
  if(o.previewKey===key)o.preview={...data,stamp}
 }catch(e){if(o===view()&&o.previewKey===key)message(e.message)}
 finally{if(o.previewKey===key){o.checking=false;if(o===view())render()}}
}
// Decode only the displayed observation. Keep the timeline index numeric
// so timestamp lookup and stepping never require decoding adjacent frames.
let lastFuelRow=null, lastFuelPoints=null;
function fuelPoints(row){
 if(typeof row[1]!=='string')return row;
 if(row===lastFuelRow)return lastFuelPoints;
 const bytes=atob(row[1]),points=[row[0]];
 for(let i=0;i<bytes.length;i+=2){
  const value=bytes.charCodeAt(i)|(bytes.charCodeAt(i+1)<<8);
  points.push(value>=32768?value-65536:value)
 }
 lastFuelRow=row;lastFuelPoints=points;
 return points
}
function drawFuel(data,t,W,H,s){
 const info=$('fuelCount');let n=0,valid=false;
 const ring=(x,y,d,confidence)=>{
   ++n;
   c.beginPath();c.arc(x,y,Math.max(4*s,d*.64+1.1*s),0,Math.PI*2);
   c.strokeStyle='#041014cc';c.lineWidth=3.8*s;c.stroke();
   c.strokeStyle=confidence>=.2?'#52f5ff':confidence<0?'#a1e3f4ac':'#9dfbff';c.lineWidth=(confidence>=.2?2.25:1.55)*s;c.stroke()
 };
 c.save();
 if($('showFuel').checked&&data?.observed?.length&&t>=-.0005&&t<=data.duration){
   const frame=nearest(data.observed,t),sx=W/data.dimensions[0],sy=H/data.dimensions[1];
   valid=true;
   if($('otherFuel').checked&&data.background?.length){
    const list=data.background;
    let i=frameIndex(list,frame[0]);
    if(i&&list[i][0]>frame[0])i--;
    const other=fuelPoints(list[i]);
    c.save();c.beginPath();
    for(let j=1;j<other.length;j+=4){
     const x=other[j]*sx,y=other[j+1]*sy,r=Math.max(3*s,other[j+2]*sx*.59);
     c.moveTo(x+r,y);c.arc(x,y,r,0,Math.PI*2);n++
    }
    c.lineWidth=1.65*s;c.strokeStyle='#8cdae7a8';c.stroke();c.restore()
   }
   const row=fuelPoints(frame);
   const scale=data.observationScale||1;
   for(let i=1;i<row.length;i+=4)ring(row[i]*sx/scale,row[i+1]*sy/scale,row[i+2]*sx/scale,row[i+3]/100)
 }else if(!data&&$('showFuel').checked&&view().preview&&v.paused&&Math.abs(view().preview.stamp-v.currentTime)<.4/frameRate()){
   valid=true;
   for(const [x,y,d,p] of view().preview.points)ring(x*W,y*H,d*W,p)
 }
 c.restore();
 const text=valid?n+' seen':'';
 if(text!==info.textContent)info.textContent=text
}
function takeSample([x,y,w,h]){
 const tmp=document.createElement('canvas');tmp.width=tmp.height=3;
 const ctx=tmp.getContext('2d',{willReadFrequently:true});
 ctx.drawImage(v,Math.round((x+w/2)*v.videoWidth)-1,Math.round((y+h/2)*v.videoHeight)-1,3,3,0,0,3,3);
 const rgb=ctx.getImageData(0,0,3,3).data;
 const [r,g,b]=[0,1,2].map(k=>Array.from({length:9},(_,i)=>rgb[4*i+k]).sort((a,b)=>a-b)[4]);
 const V=Math.max(r,g,b),delta=V-Math.min(r,g,b);
 const S=Math.round(delta/Math.max(V,1)*255);
 const hue=(Math.round(30*(V===r?(g-b)/delta:V===g?2+(b-r)/delta:4+(r-g)/delta))+180)%180;
 if(!Number.isFinite(hue)||hue<7||hue>56||S<19||V<42){
   $('drawHint').textContent='Choose the yellow center of a ball. Try Zoom for a closer view.';paint();return
 }
 const diam=Math.max(w,h/view().aspect);
 conf().fuelColor=[hue,S,V];
 if(w*v.videoWidth>=1.8&&h*v.videoHeight>=1.8&&diam>=.0004&&diam<=.2)conf().ballWidth=+diam.toFixed(6);
 view().preview=null;mark=null;render();previewFrame()
}
function addAnchor(box){
 const r=conf().robots[mark.index],stamp=+time().toFixed(4);
 if(stamp<(r.first||0)||stamp>=conf().length){
   $('drawHint').textContent='Choose a frame after the first sighting, inside the analysis range.';paint();return
 }
 r.anchors=(r.anchors||[]).filter(a=>Math.abs(a.time-stamp)>.5/frameRate());
 r.anchors.push({time:stamp,box});r.anchors.sort((a,b)=>a.time-b.time);
 mark=null;view().anchorChanged=true;message();render()
}
function toolPanel(a,res){
 const anchors=a.robots.flatMap((r,i)=>(r.anchors||[]).map((p,j)=>'<div class="line"><b>'+r.team+'</b><button class="small" data-jumpanchor="'+p.time+'">'+fmt(p.time)+'</button><button class="minor" data-removeanchor="'+i+','+j+'">Remove</button></div>')).join('');
 let html='';
 if(mark&&mark.type!=='corners')html+='<button class="wide" id="unmark">Cancel selection</button>';
 if(res)html+='<div class="note">'+res.engine+' · '+res.frames.toLocaleString()+' frames · '+res.checks.toLocaleString()+' AI checks'+(res.timingFallbacks?' · '+res.timingFallbacks+' estimated timestamps':'')+'</div>';
 if(res?.fuelPixels){
   const sizes=['red','blue'].filter(side=>res.fuelPixels[side]).map(side=>(side==='red'?'Red ':'Blue ')+Number(res.fuelPixels[side]).toFixed(1)+' px');
   if(sizes.length)html+='<div class="note" id="fuelScale">FUEL size at HUB · '+sizes.join(' · ')+(res.faintObservations?' · '+Number(res.faintObservations).toLocaleString()+' faint flight points':'')+'</div>'
 }
 if(!res&&!demo){
   html+='<div class="sub">FUEL calibration</div><div class="pair"><button id="sampleFuel">Sample FUEL</button><button id="resetFuel" '+(a.fuelColor||a.ballWidth?'':'disabled')+'>Reset to auto</button></div>'+
     '<div class="note">'+(a.fuelColor?'Custom color'+(a.ballWidth?' · '+(a.ballWidth*v.videoWidth).toFixed(1)+' px diameter':' · Auto diameter'):'Auto size from each HUB. For small or dim FUEL, zoom in and outline one ball.')+'</div>';
   const p=view().preview;
   if(p?.diameters&&Math.abs(p.stamp-v.currentTime)<.4/frameRate()){
     const sizes=p.diameters.map(q=>(q*v.videoWidth).toFixed(1)+' px');
     html+='<div class="note" id="fuelScale">'+(p.regions?'Distant FUEL · '+p.regions+' close-up checks':'Full frame')+' · '+sizes.join(' / ')+' diameter in video</div>'
   }
 }
 if(a.robots.length)html+='<details class="relock" '+(mark?.type==='anchor'||view().anchorChanged||view().anchorPanel?'open':'')+'><summary>Correct a robot track'+(anchors?' · '+a.robots.reduce((n,r)=>n+(r.anchors||[]).length,0):'')+'</summary><p>Pause where a team loses its track. Mark the bumper there to restart tracking from that frame.</p><div class="pair"><select id="anchorTeam" aria-label="Team to reposition">'+a.robots.map((r,i)=>'<option value="'+i+'">'+r.team+'</option>').join('')+'</select><button id="anchor">Mark here</button></div>'+anchors+(view().anchorChanged?'<p class="warn">'+(res?'Analyze again to apply changes. Export shot edits first.':'Run analysis to apply the new positions.')+'</p>':'')+'</details>';
 return html
}
function bindTools(){
 const a=view(),res=output?.views[current];
 if($('roster'))$('roster').onclick=rosterForm;
 const hint=zoomPicking?'Tap the part of the video to magnify.':!mark?'':mark.type==='sample'?'Tap a yellow center or outline one FUEL ball.':mark.type==='corners'?'Tap the '+corners[mark.points.length]+' field corner.':'Drag around the '+(mark.type==='hub'?mark.side+' HUB opening':mark.team+' bumper')+'.';
 $('drawHint').textContent=hint;$('drawHint').hidden=!hint;
 $('preview').hidden=!!res;$('preview').disabled=busy||a.checking||!!mark;
 $('otherLabel').hidden=!res;
 $('preview').textContent=a.checking?'Checking…':'Check FUEL';
 const rate=frameRate(),steps=res?[rate]:[20,23.976,24,25,29.97,30,48,50,59.94,60,90,120,240];
 $('stepRate').innerHTML=steps.map(x=>'<option value="'+x+'">'+x+' fps</option>').join('');
 $('stepRate').value=String(rate);$('stepRate').disabled=!!res;
 if($('sampleFuel'))$('sampleFuel').onclick=()=>begin({type:'sample'});
 if($('resetFuel'))$('resetFuel').onclick=()=>{
   delete conf().fuelColor;delete conf().ballWidth;a.preview=null;mark=null;render();previewFrame()
 };
 if($('anchor')){
   const sel=$('anchorTeam');
   if(a.anchorIndex<conf().robots.length)sel.value=a.anchorIndex;
   sel.onchange=()=>a.anchorIndex=+sel.value;
   const detail=$('anchor').closest('details');detail.ontoggle=()=>{if(detail.isConnected)a.anchorPanel=detail.open};
   $('anchor').onclick=()=>{
     const index=+sel.value;
     begin({type:'anchor',index,team:conf().robots[index].team})
   }
 }
 document.querySelectorAll('[data-jumpanchor]').forEach(b=>b.onclick=()=>{v.pause();v.currentTime=conf().start+Number(b.dataset.jumpanchor)});
 document.querySelectorAll('[data-removeanchor]').forEach(b=>b.onclick=()=>{
   const [i,j]=b.dataset.removeanchor.split(',').map(Number);conf().robots[i].anchors.splice(j,1);a.anchorChanged=true;render()
 })
}
function rosterForm(){
 const currentRoster=conf().roster||cams.find(o=>o.config.roster)?.config.roster||view().banner||{};
 modal('Match roster','<form id="rosterForm"><p>Optional. Enter up to three team numbers per alliance, separated by spaces or commas. The same roster helps read bumpers in every view. Leave both blank to clear it.</p>'+
 ['red','blue'].map(side=>'<label>'+dot(side)+(side==='red'?'Red':'Blue')+'<input type="text" id="roster-'+side+'" maxlength="32" autocomplete="off"></label>').join('')+
 '<p id="issue" class="warn"></p><button class="bright">Save &amp; find bumpers</button></form>');
 for(const side of ['red','blue'])$('roster-'+side).value=(currentRoster[side]||[]).join(' ');
 $('rosterForm').onsubmit=e=>{
   e.preventDefault();const used=new Set(),a={};
   for(const side of ['red','blue']){
     const items=$('roster-'+side).value.split(/[\s,]+/).filter(Boolean);
     if(items.length>3||items.some(q=>!/^\d{1,5}$/.test(q)))return $('issue').textContent='Use up to three numbers on each side.';
     for(const team of items){
       if(used.has(team))return $('issue').textContent='Each team can appear only once.';
       if(teams().some(r=>r.team===team&&r.side!==side))return $('issue').textContent='Check the alliance for '+team+'.';
       used.add(team)
     }
     a[side]=items
   }
   for(const o of cams){
     o.config.roster=used.size?a:undefined;
     o.banner=null;o.skipBanner=!used.size;o.reading=false
   }
   guesses=[];$('dialog').close();render();suggest()
 }
}
function mobileSummary(){
 const html=rows().map(r=>'<article><div class="between"><strong>'+dot(r.side)+r.team+'</strong><strong>'+(output?r.made+' / '+r.attempts+' made · '+r.rate:'Ready')+'</strong></div>'+
 (output?'<div class="scoutingline"><span>'+r.miss+' missed</span><span>'+r.unknown+' unknown</span><span class="'+(r.review?'warn':'')+'">'+r.review+' to review</span></div><div class="scoutingline"><span>Burst <b>'+r.burst_bps+' BPS</b></span><span>Peak 1 s <b>'+r.peak_bps+'</b></span></div>':'')+'</article>').join('');
 $('stats').insertAdjacentHTML('beforeend','<div class="teamcards">'+html+'</div>')
}

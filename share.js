'use strict';
// A shared session lives only on the PC. Each upload has a random immutable ID,
// so two browsers can never confuse files that occupy the same view number.
let sessionId='',revision=0,shared=false,connected=false,watching=false;
let activeUpload=null,unsaved=false,saving=false,reviewSeq=0,restoring=false;
const wait=ms=>new Promise(ok=>setTimeout(ok,ms));
const randomId=()=>[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');
const cloneData=value=>JSON.parse(JSON.stringify(value));

function syncLine(text,reload=false){
 $('syncline').hidden=!text;
 $('syncstate').textContent=text;
 $('reloadMatch').hidden=!reload;
}
function shareState(){
 $('shareSetup').hidden=!shared||!!output||busy||demo||!cams.length;
 $('shareSetup').disabled=!!mark||saving||restoring||cams.some(o=>o.scanning==='corners');
 $('run').disabled=$('run').disabled||saving||restoring;
 if(busy)$('mode').disabled=true;else $('mode').disabled=false;
}
async function getData(url){
 const r=await fetch(url,{cache:'no-store'});
 if(!r.ok){let info;try{info=await r.json()}catch{}throw Error(info?.message||'Cannot open this PC session.')}
 return r.json()
}
async function post(item,body='',extra={}){
 const r=await fetch(item,{method:'POST',headers:{'X-ArcScout':'1',...extra},body});
 const data=await r.json();
 if(!r.ok){const ex=Error(data.message||'Cannot reach the PC.');ex.status=r.status;throw ex}
 return data
}
function progress(label,n){
 $('percent').textContent=Math.round(100*n)+'%';
 $('progressText').textContent=label;
 document.querySelector('progress').value=n
}
function transfer(o,i,offset){
 const file=o.file,total=file.size,part=file.slice(offset,Math.min(total,offset+8*1024**2),file.type||'video/mp4');
 return new Promise((resolve,reject)=>{
  const req=new XMLHttpRequest();activeUpload=req;
  req.open('POST','upload/'+o.id+'/'+offset+'/'+total);
  req.setRequestHeader('X-ArcScout','1');
  req.upload.onprogress=e=>progress('Sending view '+(i+1)+' of '+cams.length+' to PC',(offset+e.loaded)/total);
  req.onload=()=>{
   try{
    const info=JSON.parse(req.responseText);
    if(req.status!==200)throw Error(info.message||'Cannot send this video.');
    resolve(info.received)
   }catch(ex){reject(ex)}
  };
  req.onabort=()=>reject(Error('Transfer cancelled.'));
  req.onerror=req.ontimeout=()=>reject(TypeError('Check the PC and Wi-Fi connection.'));
  req.timeout=100000;
  req.onloadend=()=>{if(activeUpload===req)activeUpload=null};
  req.send(part)
 })
}
async function uploadView(i){
 const o=cams[i];
 if(o.uploaded)return;
 if(!o.file?.size||o.file.size>12*1024**3)throw Error('Choose a nonempty video up to 12 GB.');
 o.id??=randomId();o.offset??=0;
 let retries=0;
 while(o.offset<o.file.size){
  if(cancelled)throw Error('Transfer cancelled.');
  try{
   o.offset=await transfer(o,i,o.offset);
   retries=0;
  }catch(e){
   if(cancelled||!(e instanceof TypeError)||++retries>5)throw e;
   progress('Reconnecting to PC…',o.offset/o.file.size);
   await wait(650*retries)
  }
 }
 o.uploaded=true
}
function setResults(result,edits){
 output=result;events=cloneData(edits??result.events);unsaved=false;
 for(const o of cams)o.anchorChanged=false;
 $('filter').innerHTML='<option value="">All teams</option>'+teams().map(r=>'<option>'+r.team+'</option>').join('');
 $('flagged').checked=false;
 if(v.readyState>=1)v.currentTime=conf().start;
 nav('desk');
 if(demo)compare();
 syncLine(shared?'Shared review · Changes save to the PC':'Review saved in this PC session')
}
async function monitorJob(){
 if(watching)return;
 watching=true;
 let retries=0;
 try{
  for(;;){
   let a;
   try{
    a=await getData('status');
    retries=0
   }catch{
    if(++retries>20)throw Error('Lost connection to the PC. Reopen your link to return to the match.');
    progress('Reconnecting to PC…',document.querySelector('progress').value);
    await wait(Math.min(5000,700*retries));continue
   }
   if(a.id!==sessionId){syncLine('Another match is on the PC.',true);return}
   if(a.status==='done'){
    progress('Opening review',1);
    const [result,details]=await Promise.all([getData('result/'+sessionId),getData('session')]);
    if(details.id!==sessionId)throw Error('The shared match changed. Open it again.');
    revision=details.revision;setResults(result,details.edits);return
   }
   if(a.status==='error')throw Error(a.message);
   if(a.status==='cancelled'){message('Analysis cancelled.');return}
   if(a.status!=='running')return;
   progress((a.stage||'Starting')+' · '+(a.camera+1)+'/'+cams.length+' · '+a.fps+' fps',a.progress);
   await wait(450)
  }
 }finally{watching=false}
}
async function submitMatch(analyze){
 if(busy||restoring||saving||!cams.length||(!analyze&&output)||mark)return;
 if(analyze&&!confirmClear())return;
 for(const o of cams){o.req=null;o.scanning=false}
 busy=true;guesses=[];cancelled=false;v.pause();message();render();progress('Preparing video',0);
 try{
  if(!demo)for(let i=0;i<cams.length;i++)await uploadView(i);
  if(cancelled)return;
  const sources=cams.map(o=>({id:o.id,name:o.name,aspect:o.aspect||0,layout:o.layout,manual:o.manual,
    fit:o.fit,marks:o.marks||[],left:o.left}));
  const body={previous:sessionId,revision,demo,sample:demo?cams[0].sample:undefined,mode:$('mode').value,title:$('match').textContent,sources,views:cams.map(o=>o.config)};
  const a=await post(analyze?'start':'share',JSON.stringify(body));
  sessionId=a.id;revision=a.revision;unsaved=false;
  if(!analyze){syncLine('Setup shared. Open this match on the other device.');return}
  invalidate();render();
  syncLine('Analysis runs on this PC. Reopen this session to return to it.');
  await monitorJob()
 }catch(e){
  if(e.status===409)syncLine('Changes are available on the PC.',true);
  message(e.message)
 }finally{busy=false;render()}
}
async function openSession(force=false){
 if(busy||restoring||saving)return;
 if(force&&cams.length&&!confirm('Load the shared match and replace the setup in this tab?'))return;
 restoring=true;
 try{
  const a=await getData('session');
  shared=a.shared;connected=true;
  if(cams.length&&!force){
   if(a.id!==sessionId&&a.config)syncLine('A shared match is available on the PC.',true);
   return
  }
  sessionId=a.id;revision=a.revision;
  if(!a.config){
   syncLine(shared?'Connected to the PC · Private network session':'');return
  }
  const cfg=a.config;
  $('mode').value=cfg.mode;
  truth=[];unsaved=false;
  const sample=cfg.demo?(cfg.sample||'practice'):undefined;
  if(cfg.demo){
   truth=(await getData(sample+'.json')).truth
  }
  const restored=cfg.views.map((config,i)=>{
   const s=cfg.sources[i]||{};
   return {name:s.name||'Camera '+(i+1),config,id:s.id,sample,url:cfg.demo?sample+i+'.mp4':'video/'+s.id,
       stepRate:cfg.demo&&sample!=='practice'?60:30,
       uploaded:true,tried:true,aspect:s.aspect,fit:s.fit,marks:s.marks||[],layout:s.layout,manual:s.manual||{},left:s.left}
  });
  busy=['running','done'].includes(a.status);
  init(restored,cfg.demo,cfg.title);
  if(busy){
   syncLine('Opening the match on the PC…');await monitorJob()
  }else{
   syncLine('Setup restored from the PC.');
   if(a.status==='error')message(a.message);
   if(a.status==='cancelled')message('Analysis cancelled. You can run it again.')
  }
 }catch(e){
  syncLine('Could not reopen this session. Keep the PC running and use the current link.',true);
  if(force)message(e.message)
 }finally{
  restoring=false;busy=false;if(cams.length)render()
 }
}
async function saveReview(){
 if(!output||saving||!unsaved)return;
 saving=true;shareState();
 const savedId=sessionId;
 try{
  while(unsaved&&savedId===sessionId){
   const serial=reviewSeq;
   syncLine('Saving review on the PC…');
   const update=await post('review',JSON.stringify({id:sessionId,revision,events}));
   if(savedId!==sessionId)break;
   revision=update.revision;unsaved=serial!==reviewSeq
  }
  if(savedId===sessionId)syncLine('Review saved on the PC')
 }catch(e){
  syncLine(e.status===409?e.message:'Review is only in this tab. Check Wi-Fi. ArcScout will retry.',e.status===409);
  if(e.status===409)unsaved='conflict'
 }finally{saving=false;render()}
}
function changedReview(){reviewSeq++;unsaved=true;saveReview()}
async function checkShared(){
 if(document.hidden||busy||saving||restoring||$('dialog').open)return;
 if(unsaved===true){saveReview();return}
 if(unsaved==='conflict')return;
 try{
  const s=await getData('status');
  if(!connected){
   connected=true;shared=s.shared;
   syncLine(shared?'Connected to the PC':'')
  }
  if(!s.id)return;
  if(!cams.length)await openSession();
  else if(s.id!==sessionId)syncLine('A newer shared match is ready on the PC.',true);
  else if(s.revision!==revision&&output){
   const a=await getData('session');
   if(!busy&&!saving&&!unsaved&&a.id===sessionId&&a.revision>revision&&a.edits){
    const selected=focusedShot?.prediction;
    events=a.edits;focusedShot=selected==null?null:events.find(e=>e.prediction===selected)||null;
    revision=a.revision;render();drawLog();syncLine('Review updated from the other device.')
   }
  }
 }catch{
  connected=false;syncLine('Lost connection to the PC. Reconnecting…')
 }
}
$('reloadMatch').onclick=()=>openSession(true);
$('run').onclick=()=>submitMatch(true);
$('shareSetup').onclick=()=>submitMatch(false);
$('cancel').onclick=()=>{
 cancelled=true;activeUpload?.abort();
 if(watching)post('cancel',sessionId).catch(e=>message(e.message))
};
document.addEventListener('visibilitychange',checkShared);
setInterval(checkShared,4000);
openSession();


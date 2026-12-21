"""Per-launch, local-only match workspace. All user videos live in the temporary directory."""
from pathlib import Path
import math
import re
import secrets
import threading
import shutil
from recognition import parse_roster

VIDEO_ID = r'[a-f0-9]{32}'
MEDIA = {'video/mp4','video/quicktime','video/webm','video/ogg','video/x-m4v','video/x-msvideo','video/x-matroska'}
MAX_BYTES = 12*1024**3
CHUNK_SIZE = 8*1024**2


def is_number(x):
    return type(x) in (float,int) and math.isfinite(x)


def box_ok(b):
    if not isinstance(b,list) or len(b)!=4 or not all(is_number(x) for x in b):
        return False
    x,y,w,h=b
    return 0<=x<x+w<=1.001 and 0<=y<y+h<=1.001 and w>=.003 and h>=.001


def check_view(v,ready=True):
    if 'roster' in v:parse_roster(v['roster'])
    if not (is_number(v.get('start')) and 0<=v['start']<86400 and is_number(v.get('length')) and .15<=v['length']<=14400):
        raise ValueError('Invalid clip range.')
    if not isinstance(v.get('robots'),list) or not (int(ready)<=len(v['robots'])<=6):
        raise ValueError('Mark 1–6 robot bumpers.')
    if not isinstance(v.get('hubs'),dict) or set(v['hubs'])-{'red','blue'}:
        raise ValueError('Invalid HUB selection.')
    if not all(box_ok(b) for b in v['hubs'].values()):
        raise ValueError('Please redraw the HUB opening.')
    lower=v.get('throats',{})
    if not isinstance(lower,dict) or any(side not in v['hubs'] or not isinstance(pt,list) or
            len(pt)!=2 or not all(is_number(x) and 0<=x<=1 for x in pt) for side,pt in lower.items()):
        raise ValueError('Invalid HUB funnel. Scan the field again.')
    if 'fuelColor' in v:
        sample=v['fuelColor']
        if not isinstance(sample,list) or len(sample)!=3 or not all(type(x) is int and 0<=x<=255 for x in sample) or not 7<=sample[0]<=56:
            raise ValueError('Sample the yellow center of a FUEL ball.')
    if 'ballWidth' in v and not (is_number(v['ballWidth']) and .0004<=v['ballWidth']<=.2):
        raise ValueError('Check the selected FUEL diameter.')
    teams=set()
    for r in v['robots']:
        if r['side'] not in ('red','blue') or (ready and r['side'] not in v['hubs']):
            raise ValueError('Mark the matching HUB for each robot.')
        if not re.fullmatch(r'[0-9]{1,5}',r['team']) or r['team'] in teams:
            raise ValueError('Use a unique team number for each bumper.')
        if not box_ok(r['box']):
            raise ValueError('Please redraw the bumper.')
        first=r.get('first',0)
        if not is_number(first) or not 0<=first<v['length']:
            raise ValueError('Choose the first visible bumper inside the analysis range.')
        anchors=r.get('anchors',[])
        if not isinstance(anchors,list) or len(anchors)>300 or any(not box_ok(a['box']) or not is_number(a['time']) or not first<=a['time']<v['length'] for a in anchors):
            raise ValueError('Check the timed bumper correction.')
        teams.add(r['team'])


def byte_range(value,size):
    if value is None:
        return 0,size-1
    m=re.fullmatch(r'bytes=(\d*)-(\d*)',value.strip())
    if not m or not any(m.groups()):
        raise ValueError()
    a,b=m.groups()
    start=int(a) if a else max(0,size-int(b))
    end=min(size-1,int(b)) if a and b else size-1
    if start>end:
        raise ValueError()
    return start,end


PRACTICE={'practice':2,'rapid':2,'dense':2,'twin':2,'distant':2,'gaps':1}

def check_config(raw,ready,videos):
    views=raw['views']
    if not isinstance(views,list) or not 1<=len(views)<=4 or raw['mode'] not in ('rapid','balanced','detail','fast'):
        raise ValueError('Invalid analysis settings.')
    demo=raw.get('demo') is True
    sample=raw.get('sample','practice') if demo else None
    if demo and (not isinstance(sample,str) or sample not in PRACTICE or len(views)>PRACTICE[sample]):
        raise ValueError('Invalid practice camera.')
    sources=raw.get('sources',[])
    if not demo and len(sources)!=len(views):
        raise ValueError('Upload each camera first.')
    aliases={}
    for i,v in enumerate(views):
        check_view(v,ready)
        for r in v['robots']:
            if aliases.setdefault(r['team'],r['side'])!=r['side']:
                raise ValueError('Use the same alliance for this team across all cameras.')
        if demo:continue
        a=sources[i]
        if a['id'] not in videos:
            raise ValueError('This video transfer is incomplete. Please retry.')
        if not isinstance(a.get('name'),str) or len(a['name'])>1024:
            raise ValueError('Invalid view name.')
        if not is_number(a.get('aspect',0)):
            raise ValueError('Invalid view shape.')
        # Rendered numeric geometry must survive a cross-device restore safely.
        fit=a.get('fit')
        if fit is not None and (not is_number(fit['error']) or not isinstance(fit['lines'],list)):
            raise ValueError('Invalid field alignment.')
        if a.get('layout') not in (None,'andymark','welded'):
            raise ValueError('Invalid field type.')
    return dict(views=views,mode=raw['mode'],sources=sources if not demo else [],
                title=str(raw.get('title') or 'Match')[:250],demo=demo,sample=sample)


class Session:
    def __init__(self,folder,shared):
        self.folder=Path(folder)
        self.shared=shared
        self.videos={}
        self.uploads={}
        self.lock=threading.RLock()
        self.transfer=threading.Lock()
        self.state={'status':'idle','id':'','revision':0}
        self.config=None
        self.result=None
        self.edits=None
        self.stop=threading.Event()

    def snapshot(self,include_config=False):
        with self.lock:
            a=dict(self.state,shared=self.shared)
            if include_config:
                a.update(config=self.config,edits=self.edits)
            return a

    def begin(self,data,ready):
        with self.lock:
            if self.state['status']=='running':
                raise RuntimeError('Another analysis is already running. Open the shared match to follow it.')
            if data.get('previous','')!=self.state['id'] or data.get('revision',0)!=self.state['revision']:
                raise RuntimeError('The PC has a newer match or review. Open it before replacing it.')
            cfg=check_config(data,ready,self.videos)
            self.config=cfg
            self.stop.clear()
            self.edits=self.result=None
            self.state=dict(id=secrets.token_hex(12),status='running' if ready else 'ready',revision=0,
                            progress=0,camera=0,fps=0)
            return cfg

    def receive(self,ident,offset,total,kind,data):
        if not (0<len(data)<=CHUNK_SIZE and 0<=offset<total<=MAX_BYTES and offset+len(data)<=total):
            raise ValueError('Invalid transfer size. Each view can be up to 12 GB.')
        # IDs are random per file. A previous session's files cannot be opened.
        with self.transfer:
            if ident in self.videos:
                if self.videos[ident][0].stat().st_size!=total:
                    raise ValueError('Different file for this upload. Choose it again.')
                return total
            old=self.uploads.get(ident)
            path=self.folder/(ident+'.partial')
            if old is None:
                if offset:
                    return 0
                if shutil.disk_usage(self.folder).free<total+64*1024**2:
                    raise ValueError('Free more space on the PC before sending this video.')
                old=(total,kind if kind in MEDIA else 'video/mp4')
                self.uploads[ident]=old
            if old[0]!=total:raise ValueError('This video has changed.')
            received=path.stat().st_size if path.exists() else 0
            if received!=offset:
                return received
            with path.open('ab') as fp:
                fp.write(data)
                received=fp.tell()
            if received==total:
                dest=path.with_suffix('.video')
                path.replace(dest)
                with self.lock:
                    self.videos[ident]=(dest,old[1])
                del self.uploads[ident]
            return received

    def review(self,body):
        with self.lock:
            if self.state['status']!='done' or (body.get('id'),body.get('revision'))!=(self.state['id'],self.state['revision']):
                raise RuntimeError('A newer review is on the PC. Export your local changes before reloading.')
            teams={r['team'] for v in self.config['views'] for r in v['robots']}
            n=len(self.config['views'])
            limit=max(q['duration'] for q in self.result['views'])
            events=body['events']
            if not isinstance(events,list) or len(events)>50000:
                raise ValueError('Invalid review data.')
            updated=[]
            seen=set()
            restored=set()
            for e in events:
                if e['team'] not in teams or e['result'] not in ('made','miss','unknown'):
                    raise ValueError('Check the team and result.')
                if not is_number(e['time']) or not 0<=e['time']<=limit+.001:
                    raise ValueError('Check the launch time.')
                if not isinstance(e['views'],list) or not 1<=len(e['views'])<=n or any(type(i) is not int or not 0<=i<n for i in [e['camera'],*e['views']]):
                    raise ValueError('Check the camera number.')
                ref=e.get('prediction')
                if ref is not None:
                    if type(ref) is not int or not 0<=ref<len(self.result['events']) or ref in seen:
                        raise ValueError('Check the original shot reference.')
                    seen.add(ref)
                shot=dict(team=e['team'],time=e['time'],result=e['result'],review=bool(e.get('review')),
                          prediction=ref,views=e['views'],camera=e['camera'],reason=str(e.get('reason','Manual review'))[:180])
                other=e.get('other')
                if other is not None:
                    camera=e['camera']
                    candidates=self.result['views'][camera].get('otherShooters',[])
                    if (ref is not None or type(other) is not int or not 0<=other<len(candidates)
                            or e['views']!=[camera] or (camera,other) in restored):
                        raise ValueError('Check the other shooter reference.')
                    restored.add((camera,other))
                    shot['other']=other
                updated.append(shot)
            self.edits=sorted(updated,key=lambda r:r['time'])
            self.state['revision']+=1
            return self.state['revision']


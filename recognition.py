"""Optional local models for additional FUEL evidence and bumper suggestions."""
import math
import re
import threading
import sys
import cv2 as cv
import numpy as np
from detectors import FuelNet, Network, model_path

_lock=threading.RLock()
_loaded={}

def low_memory(minimum=1400):
    """Avoid pinning optional preview models when Windows is short of memory."""
    if sys.platform!='win32':return False
    import ctypes
    class Status(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('load',ctypes.c_uint32),
                  ('ram',ctypes.c_uint64),('ram_free',ctypes.c_uint64),
                  ('commit',ctypes.c_uint64),('commit_free',ctypes.c_uint64),
                  ('remaining',ctypes.c_uint64*3)]
    state=Status()
    state.size=ctypes.sizeof(state)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):return False
    return state.commit_free<minimum*1024**2 or state.ram_free<640*1024**2

def release_optional():
    with _lock:
        _loaded.clear()

def model(key):
    with _lock:
        if key not in _loaded:
            minimum={'fuel-detector-960':900,'landmarks':2000}.get(key,1400)
            if low_memory(minimum):
                _loaded.clear()
                if low_memory(minimum):return None
            path=model_path(key)
            net=None
            if path:
                try:net=(FuelNet if key=='fuel-detector-960' else Network)(path)
                except Exception as exc:
                    print('Optional model unavailable:',key,type(exc).__name__)
            _loaded[key]=net
        return _loaded[key]

def parse_roster(values):
    if not isinstance(values,dict) or set(values)-{'red','blue'}:
        raise ValueError('Use red or blue for each roster.')
    teams={}
    for side in ('red','blue'):
        group=values.get(side,[])
        if not isinstance(group,list) or len(group)>3:raise ValueError('Use up to three teams per alliance.')
        for team in group:
            if not re.fullmatch('[0-9]{1,5}',team) or team in teams:
                raise ValueError('Enter a different number for each team.')
            teams[team]=side
    return teams

def read_bumper(reader,frame,box,side,roster):
    """Use roster candidates when available. Free reads are suggestions only."""
    h,w=frame.shape[:2]
    x,y,bw,bh=box
    patch=frame[max(0,round(y-.75*bh)):min(h,round(y+.75*bh)),
                max(0,round(x-.75*bw)):min(w,round(x+.75*bw))]
    if not patch.size or bw<23 or bh<7:return None
    image=cv.dnn.blobFromImage(patch,1/127.5,(128,32),(127.5,127.5,127.5),swapRB=True)
    tokens=np.full((6,7),12,dtype=np.int64)
    tokens[:,0]=11
    args={'image':image,'choices':tokens}
    if len(roster)>=2 and sum(c==side for c in roster.values())>=2:
        numbers=list(roster)
        for i,team in enumerate(numbers):
            tokens[i,1:len(team)+1]=[1+int(a) for a in team]
            tokens[i,len(team)+1]=0
        y=reader.run(args)
        raw=np.array([sum(float(y[i,j,tokens[i,j+1]]) for j in range(len(num)+1)) for i,num in enumerate(numbers)])
        logits=raw/4.+np.array([0. if roster[num]==side else math.log(.05) for num in numbers])
        probs=np.exp(logits-logits.max())
        probs/=probs.sum()
        best=int(probs.argmax())
        if roster[numbers[best]]==side and probs[best]>=.77 and raw[best]>-9.:
            return numbers[best],round(float(probs[best]),3),'roster'
        return None
    number=''
    likelihood=0.
    for j in range(6):
        scores=reader.run(args)[0,j]
        pick=int(np.argmax(scores))
        likelihood+=float(scores[pick])
        if likelihood<math.log(.935):return None
        if pick==0:
            if not 1<=len(number)<=5 or number[0]=='0':return None
            if roster and roster.get(number)!=side:return None
            return number,round(math.exp(likelihood),3),'digits'
        if pick>10:return None
        number+=str(pick-1)
        tokens[0,j+1]=pick
    return None

def bumper_boxes(frame,threshold=.18):
    wide=model('det-v5-960')
    if not wide:return []
    h,w=frame.shape[:2]
    det=[]
    for cls,rows in wide.boxes(frame,{3:threshold,4:threshold},.42):
        side='blue' if cls==3 else 'red'
        for row in rows:
            x,y,bw,bh=map(float,row[:4])
            p=float(row[cls+4])
            if not .14*h<y<h or not 0<x<w or not .009*w<bw<.65*w or not 1.<bw/bh<13.:continue
            # Prevent a second partial bumper on the same robot being counted twice.
            if any(abs(x-a)<.5*max(bw,c) and abs(y-b)<.65*max(bh,d)
                for s,(a,b,c,d),prob in det if s==side):continue
            det.append((side,(x,y,bw,bh),p))
    return sorted(det,key=lambda q:-q[2])

def locate(frame,roster,mask_for):
    """Use the neural box to find a robot, then use its strip for tracking."""
    h,w=frame.shape[:2]
    detections=bumper_boxes(frame)
    if not detections:return []
    hsv=cv.cvtColor(frame,cv.COLOR_BGR2HSV)
    reader=model('digits')
    found=[]
    known=set()
    for side,box,p in detections:
        if sum(a['side']==side for a in found)>=3:continue
        x,y,bw,bh=box
        x0,y0=max(0,int(x-.59*bw)),max(0,int(y-.56*bh))
        x1,y1=min(w,round(x+.59*bw)),min(h,round(y+.63*bh))
        mask=mask_for(hsv[y0:y1,x0:x1],side)
        mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,max(3,round(.1*bw))),np.uint8))
        candidates=[]
        for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            left,top,width,height=cv.boundingRect(c)
            if width<.4*bw or height<.15*bh or width<height*1.2:continue
            candidates.append((cv.contourArea(c),left+x0,top+y0,width,height))
        if candidates:
            _,a,b,c,d=max(candidates)
        else:
            a=max(0,x-bw/2);b=max(0,y-.33*bh)
            c=min(bw,w-a);d=min(.72*bh,h-b)
        if c<.009*w or d<.004*h:continue
        result=dict(side=side,box=[a/w,b/h,c/w,d/h],source='net',score=round(p,3))
        candidate=read_bumper(reader,frame,box,side,roster) if reader else None
        if candidate:
            team,quality,method=candidate
            if team not in known:
                result.update(team=team,reader=method,readScore=quality)
                known.add(team)
        found.append(result)
    return found


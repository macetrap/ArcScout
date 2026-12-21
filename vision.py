"""ArcScout video analysis. Geometry is expressed in the analysis frame, then normalized for playback."""
from pathlib import Path
import math, os, time
import cv2 as cv
import numpy as np
from detectors import FuelNet
from concurrent.futures import ThreadPoolExecutor
from field import Registration
from flightzone import FlightZone,FocusChecks,scales,collect,trace
from observations import BackgroundFuel,Samples
from attribution import Neighbors
from activity import Activity
from reacquire import Rediscovery,lettering,compatible
from recognition import locate, parse_roster
from scoreboard import read_roster
from fuelpreview import preview_fuel

cv.setNumThreads(2)
ROOT = Path(__file__).resolve().parent
def dist(x,y): return math.hypot(x,y)
def clamp(x,a,b): return min(b,max(a,x))

def mask_for(hsv,side):
    if side=='red':
        return cv.bitwise_or(cv.inRange(hsv,(0,75,42),(11,255,255)),cv.inRange(hsv,(165,65,40),(179,255,255)))
    return cv.inRange(hsv,(94,70,32),(137,255,255))

def bbox(region,w,h):
    x,y,a,b=region
    return [x*w,y*h,a*w,b*h]

def center(region):
    x,y,w,h=region
    return (x+w/2,y+h/2,w,h)

def crop(im,x,y,w,h):
    H,W=im.shape[:2]
    return im[clamp(round(y-h/2),0,H):clamp(round(y+h/2),0,H),clamp(round(x-w/2),0,W):clamp(round(x+w/2),0,W)]

def suggestions(jpeg,roster=None,*,with_banner=False):
    """Find likely bumper strips at the chosen start frame. Team assignment stays explicit."""
    frame=cv.imdecode(np.frombuffer(jpeg,dtype=np.uint8),cv.IMREAD_COLOR)
    if frame is None: raise ValueError("Wait for the video to finish seeking.")
    h,w=frame.shape[:2]
    hsv=cv.cvtColor(frame,cv.COLOR_BGR2HSV)
    detected=None
    if with_banner and not roster:
        try:
            detected=read_roster(frame)
            if detected:
                roster=parse_roster(detected)
        except Exception as exc:
            print('Scoreboard reader unavailable:',type(exc).__name__)
            detected=None
    try:found=locate(frame,roster or {},mask_for)
    except Exception as exc:
        print('Using bumper colors:',type(exc).__name__)
        found=[]
    for side in ['red','blue']:
        mask=mask_for(hsv,side)
        mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,max(3,w//170)),np.uint8))
        choices=[]
        for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            x,y,a,b=cv.boundingRect(c)
            ratio=a/b
            if not (.025*w<a<.28*w and 2.15<ratio<10 and y>.18*h and b>=4):continue
            fill=cv.contourArea(c)/(a*b)
            if fill<.47:continue
            score=fill+.5*(y/h)-.32*abs(math.log(ratio/5))+.12*min(1,a/(w*.06))
            choices.append((score,[x/w,y/h,a/w,b/h]))
        for _,box in sorted(choices,reverse=True):
            if sum(g['side']==side for g in found)>=3:break
            u,v,c,d=center(box)
            if any(abs(a-u)<.6*max(e,c) and abs(b-v)<.88*max(f,d)
                    for a,b,e,f in (center(g['box']) for g in found)):continue
            found.append(dict(side=side,box=box,source='color'))
    if with_banner:
        return dict(bumpers=found,roster=detected)
    return found

class Robot:
    def __init__(self,r,frame):
        H,W=frame.shape[:2]
        self.team,self.side=r['team'],r['side']
        self.x,self.y,self.w,self.h=center(bbox(r['box'],W,H))
        self.base=self.w
        self.vx=self.vy=self.lost=0
        self.quality=1.
        self.template=self.patch(frame,self.x,self.y,self.w,self.h)
        first=crop(frame,self.x,self.y,self.w,self.h)
        self.letters=lettering(first)
        self.rejoined=None
        self.tint=float(np.percentile(self.color(first),65)) if first.size else 0.
        self.previous=crop(frame,self.x,self.y-.16*self.w,self.w,self.h+.32*self.w).copy()
        self.match=0.
        self.timeline=[]
        self.anchors=sorted(r.get('anchors',[]),key=lambda a:-a['time'])
        self.start=float(r.get('first',0))
        self.pending=self.start>0
        self.offset=None
        if self.pending:self.anchors.append(dict(time=self.start,box=r['box']))

    def correct(self,frame,t,dt,lock):
        if not self.anchors or self.anchors[-1]['time']>t+.5*dt:return
        while self.anchors and self.anchors[-1]['time']<=t+.5*dt:
            rect=self.anchors.pop()['box']
        H,W=frame.shape[:2]
        if lock:
            x,y,w,h=bbox(rect,W,H)
            corners=np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]],np.float64)
            xy=cv.transform(corners[None],cv.invertAffineTransform(lock.matrix))[0]
            lo=np.maximum([0,0],xy.min(axis=0))
            hi=np.minimum([W,H],xy.max(axis=0))
            if np.min(hi-lo)<2:return
            rect=[lo[0]/W,lo[1]/H,(hi[0]-lo[0])/W,(hi[1]-lo[1])/H]
        past,remaining,start,offset=self.timeline[:-1],self.anchors,self.start,self.offset
        self.__init__(dict(team=self.team,side=self.side,box=rect),frame)
        self.timeline,self.anchors=past,remaining
        self.start=start
        self.offset=len(past) if offset is None else offset
        self.advance((self.x,self.y,self.w,self.h),dt,0,W,H,t)
    def rejoin(self,frame,box,t,dt,how):
        H,W=frame.shape[:2]
        x,y,w,h=box
        timeline,remaining,start,offset=self.timeline,self.anchors,self.start,self.offset
        timeline.pop()
        rect=[(x-w/2)/W,(y-h/2)/H,w/W,h/H]
        self.__init__(dict(team=self.team,side=self.side,box=rect),frame)
        self.timeline,self.anchors,self.start,self.offset=timeline,remaining,start,offset
        self.advance(box,dt,.23 if how=='number' else .42,W,H,t)
        self.rejoined=how
    def recover(self,frame):
        # A short local template search can bridge merged color masks and faded bumper fabric.
        self.match=0.
        if self.previous is None or self.lost>.65:return None
        H,W=frame.shape[:2]
        w,h=self.previous.shape[1],self.previous.shape[0]
        x=max(0,round(self.x-w)); y=max(0,round(self.y-.16*w-h*.5-w*.36))
        area=frame[y:min(H,y+h+round(.72*w)),x:min(W,x+2*w)]
        if area.shape[0]<h or area.shape[1]<w:return None
        _,score,_,(u,v)=cv.minMaxLoc(cv.matchTemplate(area,self.previous,cv.TM_CCOEFF_NORMED))
        if score<.71:return None
        cx,cy=x+u+w/2,y+v+h/2+.16*w
        # Shadows can make a blue bumper nearly black. Keep the lock only if
        # a textured patch agrees with both the previous view and the original
        # robot. This also guards against following an occluding opponent.
        if score>=.78 and dist(cx-self.x,cy-self.y)<.41*self.w:
            recent=area[v:v+h,u:u+w]
            change=cv.norm(recent,self.previous,cv.NORM_L1)/(3*w*h)
            diff=cv.norm(self.patch(frame,cx,cy,self.w,self.h),self.template,cv.NORM_L1)/(36*20*3)
            if change<22 and diff<33 and max(cv.meanStdDev(recent)[1].ravel())>18:
                self.match=score
        return cx,cy,self.w,self.h
    def patch(self,im,x,y,w,h):
        p=crop(im,x,y-.19*w,w,h+.4*w)
        return cv.resize(p,(36,20),interpolation=cv.INTER_AREA) if p.size else np.zeros((20,36,3),np.uint8)
    def color(self,im):
        b,g,r=cv.split(im)
        if self.side=='red':b,r=r,b
        return cv.subtract(b,cv.addWeighted(r,.5,g,.5,0))
    def strip(self,frame,dt):
        """Find a compact, strongly colored band close to the prediction.
        Dark blue carpet sometimes joins the general bumper mask. Require
        evidence across the width, not just a single bright pixel or stripe.
        """
        if self.tint<32 or self.lost>.18:return
        x,y=self.x+self.vx*dt,self.y+self.vy*dt
        w,h=self.w,self.h
        H,W=frame.shape[:2]
        x0,y0=max(0,round(x-.91*w)),max(0,round(y-max(1.5*h,.43*w)))
        area=frame[y0:min(H,round(y+max(1.5*h,.43*w))),x0:min(W,round(x+.91*w))]
        if area.size==0:return
        ink=cv.compare(self.color(area),max(26,.52*self.tint),cv.CMP_GT)
        ink=cv.morphologyEx(ink,cv.MORPH_CLOSE,np.ones((1,max(3,int(.22*w)|1)),np.uint8),
                            borderType=cv.BORDER_CONSTANT,borderValue=0)
        best=None
        for contour in cv.findContours(ink,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            a,b,c,d=cv.boundingRect(contour)
            if not (.68*w<c<1.36*w and .55*h<d<1.7*h and c>1.85*d):continue
            fill=cv.countNonZero(ink[b:b+d,a:a+c])/(c*d)
            if fill<.56:continue
            box=(x0+a+c*.5,y0+b+d*.5,c,d)
            if dist(box[0]-x,box[1]-y)>w*(.18+min(.1,2.4*dt)):continue
            cost=self.rate(frame,box,dt)
            if cost<.67 and (not best or cost<best[1]):best=box,cost
        return best
    def rate(self,frame,det,dt):
        x,y,w,h=det
        d=dist(x-self.x-self.vx*dt,y-self.y-self.vy*dt)/self.w
        if d>min(3,.38+dt*3+self.lost*1.6) or not .47<w/self.w<1.7 or not .38<h/self.h<2.25: return 10
        if not compatible(self,frame,det):return 10
        appearance=cv.norm(self.patch(frame,x,y,w,h),self.template,cv.NORM_L1)/(36*20*3*255)
        return d+abs(math.log(w/self.w))*.38+abs(math.log(h/self.h))*.20+appearance*1.65
    def advance(self,det,dt,cost,W,H,t):
        self.rejoined=None
        if det:
            x,y,w,h=det
            self.vx=.55*self.vx+.45*(x-self.x)/dt
            self.vy=.55*self.vy+.45*(y-self.y)/dt
            self.x,self.y=x,y
            self.w=clamp(self.w*.85+.15*w,.72*self.base,1.9*self.base)
            self.h=clamp(.88*self.h+.12*h,.085*self.w,.55*self.w)
            self.lost=0
            self.quality=clamp(1-cost*.55,.18,1)
        else:
            self.lost+=dt
            self.x=clamp(self.x+self.vx*dt,0,W)
            self.y=clamp(self.y+self.vy*dt,0,H)
            self.vx*=.82
            self.vy*=.82
            self.quality=max(0,.65-self.lost*1.7)
        self.timeline.append([round(t,3),round(self.x/W,5),round(self.y/H,5),round(self.w/W,5),round(self.h/H,5),round(self.quality,2)])

class TrackGaps:
    """Preserve the first unconfirmed frame even while the box coasts."""
    def __init__(self):
        self.pending={}
        self.intervals=[]

    def close(self,team,t,regained,how=None):
        gap=self.pending.pop(team,None)
        if not gap:return
        # Ignore a very short prediction if confidence stayed adequate.
        # A genuinely weak frame always remains discoverable in review.
        if t-gap['start']<.095 and gap['low']>.35:return
        gap.update(end=round(t,4),regained=regained)
        if how:gap['confirmedBy']=how
        self.intervals.append(gap)

    def record(self,robots,t):
        for r in robots:
            if r.pending:continue
            if r.lost>0 or r.timeline[-1][5]<=.35:
                g=self.pending.setdefault(r.team,dict(team=r.team,start=round(t,4),low=1.,lost=False))
                g['low']=min(g['low'],r.timeline[-1][5])
                g['lost'] |= r.lost>0
            else:self.close(r.team,t,True,r.rejoined)

    def finish(self,end):
        for team in list(self.pending):self.close(team,end,False)
        return sorted(self.intervals,key=lambda g:(g['start'],g['team']))

def update_robots(frame,hsv,robots,dt,t):
    H,W=frame.shape[:2]
    for side in {r.side for r in robots}:
        group=[r for r in robots if r.side==side]
        mw=min(r.w for r in group)
        # Search locally while locked. Widen the window as a robot vanishes.
        margin=lambda r:r.w*(1.45+min(3.,r.lost*3.4))
        x0=max(0,int(min(r.x-margin(r) for r in group)))
        y0=max(0,int(min(r.y-margin(r) for r in group)))
        x1=min(W,round(max(r.x+margin(r) for r in group)))
        y1=min(H,round(max(r.y+margin(r) for r in group)))
        mask=mask_for(hsv[y0:y1,x0:x1],side)
        mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,max(3,int(mw*.09))),np.uint8))
        dets=[]
        for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv.boundingRect(c)
            if w>mw*.4 and w>h*1.25 and cv.contourArea(c)>.22*w*h:
                dets.append((x+x0+w/2,y+y0+h/2,w,h))
        pairs=sorted((r.rate(frame,d,dt),i,j) for i,r in enumerate(group) for j,d in enumerate(dets))
        used=set(); matched={}
        for cost,i,j in pairs:
            if cost>1.45: break
            if i not in matched and j not in used:
                used.add(j)
                matched[i]=(dets[j],cost)
        for i,r in enumerate(group):
            d,score=matched.get(i,(None,1))
            if d is None or score>.67:
                band=r.strip(frame,dt)
                if band and not any(dist(band[0][0]-p[0],band[0][1]-p[1])<.46*r.w for k,(p,_) in matched.items() if k!=i):
                    d,score=matched[i]=band
            fallback=d is None
            if fallback:
                d=r.recover(frame)
                if d and not compatible(r,frame,d):d=None
                if d and any(dist(d[0]-other[0],d[1]-other[1])<.45*r.w for other,_ in matched.values()):d=None
            oldloss=r.lost
            r.advance(d,dt,score,W,H,t)
            if fallback and d:
                x,y,w,h=d
                patch=crop(mask,x-x0,y-y0,w,h)
                confirmed=patch.size and cv.countNonZero(patch)>.14*patch.size
                r.lost=0 if confirmed or r.match else oldloss+dt
                r.quality=round(min(.85,r.match*.87),2) if r.match else (.64 if confirmed else .32)
                r.timeline[-1][-1]=r.quality
            if d and (r.match if fallback else r.quality>.55):
                patch=crop(frame,r.x,r.y-.16*r.w,r.w,r.h+.32*r.w)
                if patch.size:r.previous=patch.copy()

def read_frame(cap,steps):
    for _ in range(steps):
        if not cap.grab():return None
    ok,im=cap.retrieve()
    if ok:return im,cap.get(cv.CAP_PROP_POS_MSEC)*.001

def analyze(file,config,mode,net,progress=lambda *_:None,stop=lambda:False,compact=False):
    # FFmpeg otherwise buffers a large set of HD frames on high-core-count PCs.
    cap=cv.VideoCapture(str(file),cv.CAP_FFMPEG,[cv.CAP_PROP_N_THREADS,2]) if hasattr(cv,'CAP_PROP_N_THREADS') else None
    if cap is None or not cap.isOpened():
        cap=cv.VideoCapture(str(file))
    if not cap.isOpened():
        raise ValueError("Cannot decode this video. Try H.264 MP4.")
    pool=ThreadPoolExecutor(max_workers=1)
    reader=ThreadPoolExecutor(max_workers=1)
    try:
        fps=cap.get(cv.CAP_PROP_FPS)
        n=int(cap.get(cv.CAP_PROP_FRAME_COUNT))
        start=float(config.get('start',0))
        length=float(config.get('length',180))
        if not 1<=fps<=240.1 or n<=0:
            raise ValueError("The video has no usable frame timing.")
        i0=round(start*fps)
        if i0:
            cap.set(cv.CAP_PROP_POS_MSEC,1000*start)
        limit=min(n,i0+round(length*fps))
        width,rate,cpu_interval,gpu_interval={
            'fast':(960,30,6,3),'balanced':(1440,60,3,2),
            'detail':(2160,240,1,1),'rapid':(1920,240,3,1)}[mode]
        step=max(1,round(fps/rate))
        interval=gpu_interval if getattr(net,'gpu',False) else cpu_interval
        period=step/fps
        observations=Samples();background=BackgroundFuel();neighbors=Neighbors();gaps=TrackGaps()
        reid=Rediscovery()
        count=checks=timingFallbacks=0
        tic=time.perf_counter()
        t=0.
        # The decoder alone accesses the capture object during the loop.
        # A single pending read bounds memory even on long recordings.
        upcoming=reader.submit(read_frame,cap,1)
        for idx in range(i0,n,step):
            if stop(): raise InterruptedError()
            decoded=upcoming.result()
            if decoded is None:break
            im,ptsTime=decoded
            if not count:
                firstPTS=ptsTime
                W=min(width,im.shape[1])
                H=round(W*im.shape[0]/im.shape[1])
            previous=t
            t=ptsTime-firstPTS
            if count and (not math.isfinite(t) or t<=previous+.0005 or t-previous>max(1.,6*period)):
                t=previous+period
                timingFallbacks+=1
            if t>=length-1e-5:break
            if idx+step<n:upcoming=reader.submit(read_frame,cap,step)
            dt=t-previous if count else period
            frame=cv.resize(im,(W,H),interpolation=cv.INTER_AREA) if im.shape[1]!=W else im
            if count==0:
                lock=Registration(frame) if config.get('steady') else None
            if lock:
                frame=lock.align(frame,t)
            if count==0:
                hubs={k:center(bbox(v,W,H)) for k,v in config['hubs'].items()}
                robots=[Robot(r,frame) for r in config['robots']]
                active={side:h for side,h in hubs.items() if any(r.side==side for r in robots)}
                size=config.get('ballWidth',0)*W
                if size and len(active)<len(hubs):
                    size=next(d for group,d in scales(hubs,size) if active.keys()<=group.keys())
                zones=[FlightZone(local,robots,d,config) for local,d in scales(active,size)]
                focus=FocusChecks(zones,W,H)
                diam,small=zones[0].diam,zones[-1].diam
                adaptive=(mode=='rapid' and not getattr(net,'gpu',False) and small>11.5 and not focus.targets and
                          period*interval<.07 and os.environ.get('ARCSCOUT_UNIFORM')!='1')
                activity=Activity(zones,period,interval) if adaptive else None
                finder=zones[0].finder
                observations.precision=4 if small<8 else 1
                pixel=float if observations.precision>1 else round
            future=None
            display_only=False
            if count%interval==0 and (activity is None or activity.due(t)):
                area=focus.choose(t)
                # With dense time samples, the magnified detector can
                # merge two adjacent releases. Keep its overlay but use
                # native-pixel motion for these small, high-rate frames.
                display_only=(area is not None and not focus.whole and period<=.0201 and small<8.)
                future=pool.submit(focus.detect,net,frame,frame if lock else im,area)
                checks+=int(area is not None and focus.whole)
            hsv=cv.cvtColor(frame,cv.COLOR_BGR2HSV)
            if count:update_robots(frame,hsv,[r for r in robots if not r.pending],dt,t)
            for r in robots:
                if r.pending:
                    r.timeline.append([round(t,3),round(r.x/W,5),round(r.y/H,5),round(r.w/W,5),round(r.h/H,5),0.])
                elif not count:
                    r.offset=0
                    r.advance((r.x,r.y,r.w,r.h),dt,0,W,H,t)
            for r in robots:r.correct(frame,t,period,lock)
            reid.inspect(frame,hsv,robots,t,dt,mask_for)
            gaps.record(robots,t)
            neighbors.observe(hsv,robots,t,mask_for)
            aerial,support=collect(zones,im,frame,hsv,None if display_only else future,t,lock)
            if activity:activity.observe(t,aerial)
            neural=future.result() if future else []
            if future:checks+=1
            # One integer record per sighting. The UI distinguishes raw FUEL
            # observations from accepted launches and scored attempts.
            # Keep faint motion-only samples at the end of the moving group.
            # Remove any that did not participate in a verified flight.
            capPoints=100*len(zones)
            if len(aerial)>capPoints:
                aerial.sort(key=lambda a:(a[3]<0,a[0]>min(h[1] for h in hubs.values()),-a[3],a[0]))
            elif small<=11.5:
                aerial.sort(key=lambda a:a[3]<0)
            row=[round(t,4)]
            tentative=0
            for y,x,d,p in aerial[:capPoints]:
                if p<0:p=0.;tentative+=1
                row.extend((pixel(x),pixel(y),pixel(d),round(100*p)))
            if len(support)>40*len(zones):support.sort(key=lambda q:-q[3])
            for y,x,d,p in support[:40*len(zones)]:
                row.extend((pixel(x),pixel(y),pixel(d),-1-round(100*p)))
            observations.append(row,tentative)
            background.record(t,hsv,neural,row,diam,finder.low,finder.high,small)
            count+=1
            if count%10==1:
                progress(.72*min(1.,(idx-i0+1)/max(1,limit-i0)),count/(time.perf_counter()-tic))
        if count<4:raise ValueError("Select an earlier starting frame or a longer video.")
        tracks={r.team:r.timeline for r in robots}
        throats={k:(x*W,y*H) for k,(x,y) in config.get('throats',{}).items()}
        sides={r.team:r.side for r in robots}
        def report(fr):
            progress(.72+.28*fr,count/max(.01,time.perf_counter()-tic))
        flights,recovered=trace(zones,observations,(W,H),tracks,sides,1/period,throats,stop,report)
        events,other=neighbors.separate(flights,tracks,sides,W,H)
        elapsed=time.perf_counter()-tic
        return dict(events=sorted(events,key=lambda a:a['time']),tracks=tracks,otherShooters=other,
            losses=gaps.finish(t+period),
            coverage={r.team:round(sum(p[5]>.35 for p in r.timeline)/max(1,count-(r.offset or 0)),3) for r in robots},
            motion=lock.timeline if lock else [],unlocked=lock.failed if lock else 0,sourceFPS=round(fps,3),
            seconds=round(elapsed,3),duration=round(t+period,3),frames=count,checks=checks,
            observed=observations.export(compact),background=background.changes.export(True),
            observationScale=observations.precision if compact else 1,
            fuelPixels={side:round(zone.diam,2) for zone in zones for side in zone.hubs},
            faintObservations=recovered,closeChecks=focus.crops,
            quietChecksSaved=activity.saved if activity else 0,
            dimensions=[W,H],engine='DirectML' if getattr(net,'gpu',False) else 'CPU',
            timingFallbacks=timingFallbacks)
    finally:
        pool.shutdown(wait=True,cancel_futures=True)
        reader.shutdown(wait=True,cancel_futures=True)
        cap.release()


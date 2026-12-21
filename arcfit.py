"""Offline FUEL association using overlapping time windows.

Coordinates inside a search window are in nominal ball diameters. A prospective
launch has to agree with several later observations in both axes. A detection can
support at most one accepted flight. A gap never creates a shot by itself.
"""
from dataclasses import dataclass
from bisect import bisect_left
import math
from collections import defaultdict
from statistics import median
import numpy as np
from observations import FrameWindow, Samples
from crossings import reassociate
import fastfit


def clip(x,lo,hi):
    return max(lo,min(hi,x))


@dataclass(slots=True)
class Seed:
    frame:int
    idx:int
    team:str
    quality:float
    ambiguous:bool
    cost:float
    hub:tuple
    size:float


@dataclass(slots=True)
class Arc:
    seed:Seed
    rank:float
    fit:tuple
    points:list


class Search:
    def __init__(self,observed,dimensions,tracks,hubs,sides,fps,diameter=None,throats=None):
        self.W,self.H=dimensions
        self.rows=observed
        self.clock=observed.clock if isinstance(observed,Samples) else [r[0] for r in observed]
        self.n=len(self.rows)
        self.step=1/fps
        self.tracks=tracks
        self.sides=sides
        self.diam=max(3.,diameter or float(np.median([x[2] for x in hubs.values()]))*.133)
        self.hubs={k:tuple(c/self.diam for c in h) for k,h in hubs.items()}
        self.throats={k:(x/self.diam,y/self.diam) for k,(x,y) in (throats or {}).items()}
        self.base={k:s[0][3]*self.W/self.diam for k,s in tracks.items()}
        capacity=max(96,math.ceil(fps*3.1))
        self.frames=FrameWindow(observed,self.diam,capacity)
        # Negative scores mark low-motion observations appended after moving
        # detections. They can confirm an existing arc after it is launched.
        self.moving=observed.moving if isinstance(observed,Samples) else [sum(p>=0 for p in r[4::4]) for r in observed]
        # Cache only the small part of the field a given fit can reach.
        # Each 2.4-diameter cell has a 1.2-diameter halo on every side.
        # Thus one lookup covers every gate without dropping close neighbours.
        self.bins=[None]*self.n
        self.bin_frames=[-1]*capacity
        self.taken=set()
        self.events=[]
        self.arcs=[]
        self.maxgap=max(.085,2.1*self.step)
        self.batch=None

    def index_frame(self,i):
        slot=i%len(self.bin_frames)
        stale=self.bin_frames[slot]
        if stale>=0:self.bins[stale]=None
        self.bin_frames[slot]=i
        cells={}
        for k,p in enumerate(self.frames[i]):
            a=math.floor(p[0]/2.4+.5)
            b=math.floor(p[1]/2.4+.5)
            pair=(k,p)
            for z in (a,a-1):
                cells.setdefault((z,b),[]).append(pair)
                cells.setdefault((z,b-1),[]).append(pair)
        self.bins[i]=cells
        return cells

    def seeds(self,i):
        possible=[]
        for team,steps in self.tracks.items():
            _,x,y,w,h,q=steps[i]
            if q<.09:
                continue
            size=max(.90*self.base[team],w*self.W/self.diam)
            possible.append((team,x*self.W/self.diam,y*self.H/self.diam,size,q))
        for j,(x,y,d,p) in enumerate(self.frames[i]):
            if j>=self.moving[i]:break
            if (i,j) in self.taken or not .39<d<2.05:
                continue
            near=[]
            for team,cx,cy,size,q in possible:
                dx,dy=(x-cx)/size,(cy-y)/size
                if not (-.82<dx<.82 and .24<dy<1.50):
                    continue
                hub=self.hubs[self.sides[team]]
                if y<hub[1]-.20*hub[2]:
                    continue
                cost=math.hypot(dx,.84*(dy-.64))+.33*(1-q)
                near.append((cost,team,q,hub,size))
            if near:
                near.sort()
                cost,team,q,hub,size=near[0]
                yield Seed(i,j,team,q,len(near)>1 and near[1][0]-cost<.19,cost,hub,size)

    def prototypes(self,seed,offsets):
        i,j=seed.frame,seed.idx
        t=self.clock[i]
        x,y,d,p=self.frames[i][j]
        hx,hy,w,h=seed.hub
        tx,ty=hx-x,y-hy
        for a,b in offsets:
            if a<=i or b<=a:continue
            da=self.clock[a]-t
            db=self.clock[b]-t
            if da<.05 or db-da<.05:continue
            for k,(xx,yy,sz,prob) in enumerate(self.frames[b]):
                if k>=self.moving[b]:break
                rise=y-yy
                if rise<max(2.7,db*8,ty*.38) or rise>db*103 or abs(xx-x)>db*(abs(tx)*2.5+10)+.8:
                    continue
                vx=(xx-x)/db
                if vx*tx<-max(5,abs(tx)*3.2):continue
                if abs(vx-tx)>max(10,abs(tx)*1.4):continue
                ex=x+da*vx
                ey=y+(yy-y)*da/db
                for l,(mx,my,md,mp) in enumerate(self.frames[a]):
                    if l>=self.moving[a]:break
                    if abs(mx-ex)>.96+.07*abs(xx-x) or y-my<da*10:continue
                    g=(ey-my)/(da*(db-da))
                    if not 5<g<84:continue
                    # Maximize robustness when the early arc is short or samples
                    # are irregular. Give measured curvature priority over time.
                    g=35+(g-35)*clip((db/.42)**2,.15,.90)
                    vy=(yy-y)/db-g*db
                    if not -98<vy<-11:continue
                    peak=-vy/(2*g)
                    if not .16<peak<1.24 or y+.5*vy*peak>hy+1.25:continue
                    if abs(x+vx*peak-hx)>max(w*1.6,abs(tx)*.9):continue
                    yield (x,y,vx,vy,0.,g)

    def sample(self,seed,fit,a,b,gate=.79,assigned=False,trial=False,support=False):
        t=self.clock[seed.frame]
        x,y,vx,vy,ax,ay=fit
        hits=[]
        deadline=max(.125,self.step*4)
        for i in range(a,b):
            u=self.clock[i]-t
            if trial and u>deadline and len(hits)<3:return []
            px=x+u*(vx+ax*u)
            py=y+u*(vy+ay*u)
            allowance=gate
            best=allowance*allowance
            pick=None
            cells=self.bins[i]
            if cells is None:cells=self.index_frame(i)
            choices=cells.get((math.floor(px/2.4),math.floor(py/2.4)),()) if gate<=1.2 else enumerate(self.frames[i])
            for k,(xx,yy,d,p) in choices:
                diff=xx-px
                if abs(diff)>allowance or abs(yy-py)>allowance:continue
                quiet=k>=self.moving[i]
                if quiet and not support:continue
                if assigned and (i,k) in self.taken:continue
                cost=diff**2+(yy-py)**2+.04*abs(d-1.)-.028*p
                if quiet:
                    if cost>.46:continue
                    cost+=.08
                if cost<best:
                    best=cost
                    pick=(i,k,u,xx,yy,d,p,math.sqrt(max(0.,cost)))
            if pick is not None:
                hits.append(pick)
            if trial and i==a and (not pick or pick[1]!=seed.idx):return []
        return hits

    @staticmethod
    def regress(hits,prior):
        # A regularized local quadratic is stable with missing measurements and
        # permits the small horizontal acceleration introduced by perspective.
        values=np.asarray(hits,dtype=float)
        u=values[:,2]
        A=np.column_stack((np.ones_like(u),u,u*u))
        weights=(1.-.4*np.minimum(1.,values[:,7]))*(.88+.24*values[:,6])
        lhs=(A.T*weights)@A
        rhs=(A.T*weights)@values[:,3:5]
        # Most horizontal acceleration comes from perspective. A strong
        # zero-centered prior keeps adjacent trajectories from exchanging tails.
        lhs[2,2]+=.003
        rhs[2,1]+=prior[5]*.003
        coeff=np.linalg.solve(lhs,rhs)
        extra=.044
        v=np.linalg.solve(lhs,[0.,0.,1.])
        coeff[:,0]-=v*coeff[2,0]*(extra/(1+v[2]*extra))
        return tuple(coeff.ravel().tolist())

    def proposals(self,i):
        t=self.clock[i]
        end=min(self.n,bisect_left(self.clock,t+.49))
        if end-i<5:return
        intervals=[]
        for aa,bb in ((.15,.345),(.20,.425),(.116,.286)):
            a=min(end-1,bisect_left(self.clock,t+aa-.5*self.step))
            b=min(end-1,bisect_left(self.clock,t+bb-.5*self.step))
            if b-a<2:
                a=i+(b-i)//2
            if (a,b) not in intervals:
                intervals.append((a,b))
        for seed in self.seeds(i):
            best=None
            trial=self.batch.candidates(seed,intervals,end) if self.batch else None
            for fit in (self.prototypes(seed,intervals) if trial is None else trial):
                hits=self.sample(seed,fit,i,end,gate=.84,assigned=True,trial=True)
                if len(hits)<max(5,(end-i)*.44):continue
                if hits[0][0]!=i or hits[0][1]!=seed.idx:continue
                # A brief string of unrelated moving objects is insufficient.
                if hits[-1][2]<.15 or hits[2][2]>max(.125,self.step*4):continue
                rank=sum(1.0+.20*h[6]-.81*h[7] for h in hits)/(end-i)-.11*seed.cost
                if best is None or rank>best.rank:
                    best=Arc(seed,rank,fit,hits)
                if rank>.992:break
            if best is None:continue
            fit=self.regress(best.points,best.fit)
            if not 5<fit[5]<95 or not -98<fit[3]<-11:continue
            hits=self.sample(seed,fit,i,end,gate=.73,assigned=True)
            if len(hits)<max(5,(end-i)*.49):continue
            if hits[0][0]!=i or hits[0][1]!=seed.idx:continue
            score=sum(1.0+.18*h[6]-.76*h[7] for h in hits)/(end-i)
            rank=score-.14*seed.cost-.0018*abs(fit[5]-38)-.002*abs(fit[4])
            if rank<.405:continue
            yield Arc(seed,rank,fit,hits)

    def extend(self,arc):
        seed=arc.seed
        i=seed.frame
        hx,hy,w,h=seed.hub
        lower=self.throats.get(self.sides[seed.team],(hx,hy))[1]
        t=self.clock[i]
        fit=arc.fit
        hits=[p for p in arc.points if p[:2] not in self.taken]
        if len(hits)<5:return
        end=hits[-1][0]+1
        while end<self.n and self.clock[end]-t<2.35:
            fit=self.regress(hits,fit)
            if not 3<fit[5]<102 or abs(fit[4])>48:break
            peak=-.5*fit[3]/fit[5]
            bridge=(len(hits)>=9 and abs(hits[-1][2]-peak)<.32 and arc.rank>.56)
            maxgap=.455 if bridge else .18
            nxt=min(self.n,end+max(1,round(.076/self.step)))
            extra=self.sample(seed,fit,end,nxt,.98,True,support=True)
            if extra:
                gap=extra[0][2]-hits[-1][2]
                if gap>maxgap:break
                if gap>.16:
                    # Several balls can completely overlap at the apex. Only
                    # bridge a long occlusion if later samples corroborate it.
                    nearby=self.sample(seed,fit,extra[0][0],min(self.n,extra[0][0]+max(4,round(.104/self.step))),1.16,True,support=True)
                    if len(nearby)<3 or not any(p[1]<self.moving[p[0]] for p in nearby):break
                hits.extend(extra)
            u=self.clock[nxt-1]-t
            if u-hits[-1][2]>maxgap:break
            if u>-.5*fit[3]/fit[5] and hits[-1][4]>max(hy,lower)+1.45:break
            end=nxt
        fit=self.regress(hits,fit)
        # Recover earlier sightings obscured during launch if the path traces
        # directly back to the tracked robot. Never extrapolate the start timestamp.
        earlier=[]
        for k in range(i-1,max(-1,i-round(.19/self.step)-1),-1):
            u=self.clock[k]-t
            x=fit[0]+u*(fit[2]+u*fit[4])
            y=fit[1]+u*(fit[3]+u*fit[5])
            _,rx,ry,rw,rh,q=self.tracks[seed.team][k]
            dx=(x-rx*self.W/self.diam)/seed.size
            dy=(ry*self.H/self.diam-y)/seed.size
            if abs(dx)>.83 or dy<.34 or dy>1.65:break
            more=self.sample(seed,fit,k,k+1,.68,True)
            if more:
                earlier.extend(more)
            if (earlier[-1][2] if earlier else 0.)-u>max(.105,2.1*self.step):break
        if earlier:hits=earlier[::-1]+hits
        return Arc(seed,arc.rank,fit,hits)

    def resolve(self,arc,allow_deflection=True):
        seed,fit,hits=arc.seed,arc.fit,arc.points
        x,y,vx,vy,ax,ay=fit
        hx,hy,w,h=seed.hub
        tx,ty=self.throats.get(self.sides[seed.team],(hx,hy))
        if not 9<ay<93 or not -105<vy<-10:return
        peak=-vy/(2*ay)
        if not .11<peak<1.25:return
        rise=hits[0][4]-min(p[4] for p in hits)
        if rise<max(.64*seed.size,3.):return
        if hits[0][4]+vy*peak*.5>hy+.46*w:return
        if hits[-1][2]-hits[0][2]<.15:return
        last=hits[-1]
        status='unknown'
        reason='Flight lost before the rim'
        review=seed.ambiguous or seed.quality<.5 or arc.rank<.54
        descent=[p for p in hits if p[2]>peak-.015]
        if descent and last[2]>peak+.04:
            for prev,cur in zip(descent,descent[1:]):
                if not prev[4]<=hy<=cur[4] or prev[4]==cur[4]:continue
                cx=prev[3]+(cur[3]-prev[3])*(hy-prev[4])/(cur[4]-prev[4])
                if abs(cx-hx)>.5*w:
                    status='miss';reason='Outside the opening'
                elif last[4]>max(hy,ty)+max(h*.7+1.,2.0):
                    status='miss';reason='Visible below the rim'
                elif ty>hy+.3 and last[4]>hy+.75 and abs(last[3]-tx)>.56*w:
                    status='miss';reason='Left the funnel';review=True
                else:
                    status='made';reason='Descended into the opening'
                    review=review or abs(cx-hx)>.4*w or (ty>hy+.3 and last[4]<ty-.9)
                break
            if status=='unknown':
                disc=vy*vy-4*ay*(y-hy)
                arrival=(-vy+math.sqrt(max(disc,0.)))/(2*ay)
                cx=x+arrival*(vx+arrival*ax)
                close=hy-last[4]<=max(.74*h,1.48)
                strong=(arc.rank>.71 and len(descent)>=4 and last[0]<self.n-2 and
                        last[2]>peak+.13 and hy-last[4]<2.35 and abs(cx-hx)<.47*w)
                brief=disc>0 and 0<=arrival-last[2]<max(.1 if strong else .071,1.55*self.step)
                if last[0]<self.n-2 and (close or brief) and abs(cx-hx)<.5*w and abs(last[3]-hx)<.56*w and last[4]<=hy+1.25:
                    status='made';reason='Disappeared at the rim';review=True
                elif last[4]>hy+.45*h or (close and abs(cx-hx)>.6*w):
                    status='miss';reason='Outside the opening';review=True
        if status=='unknown':
            rebound=self.deflection(arc,peak) if allow_deflection else None
            if rebound:
                hits.extend(rebound)
                last=hits[-1]
                status='made'
                reason='Deflection into the opening'
            review=True
            if status=='unknown' and last[0]>=self.n-2:reason='Clip ends during flight'
        path=[[round(self.clock[p[0]],4),round(p[3]*self.diam/self.W,5),round(p[4]*self.diam/self.H,5)] for p in hits]
        return dict(team=seed.team,time=round(path[0][0],3),end=round(path[-1][0],3),result=status,
                    reason=('Close robots · ' if seed.ambiguous else '')+reason,review=review,
                    neural=any(p[6]>0 for p in hits),path=path)

    def deflection(self,arc,peak):
        # Near the back net the horizontal velocity can reverse abruptly.
        # Only follow a turn if multiple descending observations corroborate
        # it and the new path actually reaches the calibrated opening.
        seed=arc.seed
        hx,hy,w,h=seed.hub
        px,py,vx,vy,ax,ay=arc.fit
        p=arc.points[-1]
        if (p[2]<peak+.09 or arc.rank<.60 or not .4<hy-p[4]<3.6 or
                abs(p[3]-hx)>.57*w or len(arc.points)<9):return []
        speed=vy+2*ay*p[2]
        if speed<5:return []
        last=p
        added=[]
        t=self.clock[seed.frame]
        for i in range(p[0]+1,self.n):
            u=self.clock[i]-t
            if u-p[2]>.19 or u-last[2]>max(.085,2.4*self.step):break
            dt=u-last[2]
            best=None
            for j,(x,y,d,prob) in enumerate(self.frames[i]):
                if (i,j) in self.taken or not .43<d<1.75:continue
                dx=x-last[3];dy=y-last[4]
                if abs(x-hx)>.51*w or abs(x-hx)>abs(last[3]-hx)+.19:continue
                if not .10<dy<1.45*speed*dt+.45 or abs(dx)>max(.62,dt*27):continue
                if not added and dx*(vx+2*ax*p[2])>=0:continue
                if added and dx*(last[3]-p[3])<-.08:continue
                cost=abs(dy-speed*dt)+.22*abs(dx)+.22*abs(d-1.)-.16*prob
                if best is None or cost<best[0]:best=(cost,(i,j,u,x,y,d,prob,0.))
            if best is None:continue
            cost,last=best
            added.append(last)
            if (len(added)>=2 and abs(last[3]-hx)<.45*w and
                    hy-.29*h<=last[4]<=hy+.54*h and abs(last[3]-p[3])>.42 and
                    any(z[1]<self.moving[z[0]] for z in added)):
                return added
        return []

    def refine_origins(self):
        """Build short-lived launch position estimates for each moving bumper.

        A piece moving inside a hopper sometimes lands on an extrapolated arc.
        Only trim those leading points if several good flights on the same team
        establish a consistent release height. Never invent a launch in a gap.
        """
        profiles=defaultdict(list)
        def relative(p,team):
            _,x,y,w,h,q=self.tracks[team][p[0]]
            size=max(.90*self.base[team],w*self.W/self.diam)
            return (p[3]-x*self.W/self.diam)/size,(y*self.H/self.diam-p[4])/size
        for a,e in zip(self.arcs,self.events):
            if a.rank<.60 or a.seed.quality<.42:continue
            team=e['team']
            dx,dy=relative(a.points[0],team)
            profiles[team].append((e['time'],dx,dy))
        for points in profiles.values():points.sort()
        def nearby(team,t):
            values=profiles[team]
            return values[bisect_left(values,(t-1.1,)):bisect_left(values,(t+1.1,))]
        for a,e in zip(self.arcs,self.events):
            team=e['team'];t=e['time']
            recent=nearby(team,t)
            if len(recent)>=5:
                levels=[p[2] for p in recent]
                height=median(levels)
                lo=height-max(.145,2.8*median(abs(v-height) for v in levels))
                k=0
                while k+5<len(a.points) and self.clock[a.points[k+1][0]]-t<=.084:
                    dx,dy=relative(a.points[k],team)
                    if dy>=lo or a.points[k][6]>.30:break
                    k+=1
                if k:
                    self.taken.difference_update(p[:2] for p in a.points[:k])
                    a.points=a.points[k:]
                    e['path']=e['path'][k:]
                    e['time']=round(e['path'][0][0],3)
            # A neighboring team can cross behind an idle bumper. Resolve a
            # close call only when its measured muzzle and burst both agree.
            if a.seed.ambiguous and len(recent)<3:
                matches=[]
                for alt in self.tracks:
                    if alt==team or self.sides[alt]!=self.sides[team]:continue
                    others=nearby(alt,t)
                    if len(others)<5 or min(abs(u-t) for u,_,_ in others)>.23:continue
                    if self.tracks[alt][a.points[0][0]][5]<.42:continue
                    ex=median(p[1] for p in others);ey=median(p[2] for p in others)
                    p=a.points[0]
                    dx,dy=relative(p,alt)
                    fit=a.fit
                    size=self.base[alt]
                    # A ball that first emerges from behind the adjacent
                    # machine may already be above the usual release point.
                    distance=math.hypot(dx-ex,.69*(dy-ey))
                    if dy>ey:
                        for u in (.033,.067,.1,.133,.166):
                            du=p[2]-u
                            x=dx-u*(fit[2]+fit[4]*(p[2]+du))/size
                            y=dy+u*(fit[3]+fit[5]*(p[2]+du))/size
                            distance=min(distance,math.hypot(x-ex,.69*(y-ey))+.6*u)
                    if distance<.43:matches.append(alt)
                if len(matches)==1:
                    e['team']=matches[0]
                    e['review']=True
                    e['reason']='Close robots · Check launch position'

    def release_profiles(self,hidden):
        """Local release positions and vectors, measured on strong tracks."""
        min_rank,min_quality,n,lo,hi=(.61,.35,9,.27,1.25) if hidden else (.62,.42,7,.33,1.4)
        profiles=defaultdict(list)
        for a,e in zip(self.arcs,self.events):
            if a.rank<min_rank or a.seed.quality<min_quality or len(a.points)<n:continue
            team=e['team']
            f,_,u,x,y,*_=a.points[0]
            _,cx,cy,w,h,q=self.tracks[team][f]
            size=max(self.base[team]*.90,w*self.W/self.diam)
            dx,dy=(x-cx*self.W/self.diam)/size,(cy*self.H/self.diam-y)/size
            _,_,vx,vy,ax,ay=a.fit
            if not lo<dy<hi:continue
            profiles[team].append((self.clock[f],dx,dy,vx+2*ax*u,vy+2*ay*u,ax,ay))
        for key in profiles:profiles[key].sort()
        return profiles

    def reject_outliers(self,profiles):
        keep=[]
        for i,(a,e) in enumerate(zip(self.arcs,self.events)):
            team=e['team'];prior=profiles[team]
            t=e['time']
            nearby=prior[bisect_left(prior,(t-1.32,)):bisect_left(prior,(t+1.32,))]
            if len(nearby)<5 or a.rank>=.57:
                keep.append(i);continue
            f,_,u,x,y,*_=a.points[0]
            _,cx,cy,w,h,q=self.tracks[team][f]
            size=max(self.base[team]*.90,w*self.W/self.diam)
            dx,dy=(x-cx*self.W/self.diam)/size,(cy*self.H/self.diam-y)/size
            _,_,vx,vy,ax,ay=a.fit
            actual=(dx,dy,vx+2*ax*u,vy+2*ay*u,ay)
            df=[]
            for c,series,base in zip(actual,[list(zip(*nearby))[j] for j in (1,2,3,4,6)],(.38,.47,11.,13.,19.)):
                val=median(series)
                scale=max(base,3.8*median(abs(v-val) for v in series))
                df.append(abs(c-val)/scale)
            if sum(v*v for v in df)>2.9 and len(a.points)<.72/self.step:
                self.taken.difference_update(p[:2] for p in a.points)
                continue
            keep.append(i)
        self.arcs=[self.arcs[i] for i in keep]
        self.events=[self.events[i] for i in keep]

    def rising(self,seed,x,y,end,motion,hidden):
        # A longer search can span a brief occlusion behind a pile or robot.
        # It needs a distinct start and at least five later observations.
        dx,dy,ax,ay=motion
        frame=seed.frame
        count=end-frame
        size=seed.size
        vectors=([(dx*u,dy*v) for u in (1.,.85,1.15) for v in (1.,.94,1.06)] if hidden
                 else [(dx*k,dy*k) for k in (1.,.90,1.1)])
        best=None
        for vx,vy in vectors:
            fit=(x,y,vx,vy,ax,ay)
            points=self.sample(seed,fit,frame,end,.85 if hidden else .68,True)
            if not points or points[0][:2]!=(frame,seed.idx):continue
            if hidden:
                if len(points)<max(6,count*.39) or points[1][2]>.21:continue
                if points[-1][2]<.34 or y-points[-1][4]<max(.74*size,4.):continue
                if sum(p[2]>.14 for p in points)<5:continue
                if max(b[4]-a[4] for a,b in zip(points,points[1:]))>.43:continue
                rank=sum(1.+.25*p[6]-.74*p[7] for p in points)/count
                if rank<.31:continue
            else:
                if len(points)<max(5,count*.5) or points[2][2]>max(.115,self.step*3.1):continue
                if points[-1][2]<.144 or y-points[-1][4]<max(.55*size,3.5):continue
                if max(b[4]-a[4] for a,b in zip(points,points[1:]))>.13:continue
                rank=sum(1.+.22*p[6]-.78*p[7] for p in points)/count
                if rank<.41:continue
            if best is None or rank>best.rank:
                best=Arc(seed,rank,fit,points)
        return best

    def recover(self,stop,hidden=False):
        """Separate overlapping launches using neighbours as trajectory priors.

        Every release needs its own chain of free, rising observations. The
        burst rate never determines the shot count.
        """
        profiles=self.release_profiles(hidden)
        if not hidden:self.reject_outliers(profiles)
        if hidden:
            window,horizon,min_nearby,duration,min_frames=.50,1.75,3,.52,7
            low,high,initial,max_shared=.43,1.95,2,.18
        else:
            window,horizon,min_nearby,duration,min_frames=.14,1.32,4,.31,5
            low,high,initial,max_shared=.50,1.84,3,.25
        pool=[]
        for team,prior in profiles.items():
            if len(prior)<4:continue
            hub=self.hubs[self.sides[team]]
            for frame,(t,cx,cy,w,h,q) in enumerate(self.tracks[team]):
                if frame%60==0 and stop():raise InterruptedError()
                if q<.36:continue
                first=bisect_left(prior,(t-window,))
                if first==len(prior) or prior[first][0]>t+window:continue
                nearby=prior[bisect_left(prior,(t-horizon,)):bisect_left(prior,(t+horizon,))]
                if len(nearby)<min_nearby:continue
                size=max(self.base[team]*.90,w*self.W/self.diam)
                u,v,*motion=[median(s) for s in list(zip(*nearby))[1:]]
                ex=cx*self.W/self.diam+u*size
                ey=cy*self.H/self.diam-v*size
                rx,ry=(max(.25*size,1.4),max(.22*size,1.20)) if hidden else (max(.26*size,1.32),max(.16*size,.94))
                end=bisect_left(self.clock,t+duration)
                if end-frame<min_frames:continue
                for j,(x,y,d,p) in enumerate(self.frames[frame]):
                    if j>=self.moving[frame]:break
                    if (frame,j) in self.taken or not low<d<high:continue
                    if abs(x-ex)>rx or abs(y-ey)>ry:continue
                    best=self.rising(Seed(frame,j,team,q,False,0.,hub,size),x,y,end,motion,hidden)
                    if best:pool.append(best)
        for i,a in enumerate(sorted(pool,key=lambda a:-a.rank)):
            if i%60==0 and stop():raise InterruptedError()
            if any(p[:2] in self.taken for p in a.points[:initial]):continue
            if sum(p[:2] in self.taken for p in a.points)>max_shared*len(a.points):continue
            b=self.extend(a)
            if not b:continue
            e=self.resolve(b)
            if not e:continue
            e['review']=True
            e['reason']=('Partly hidden launch · ' if hidden else 'Overlapping launches · ')+e['reason']
            self.arcs.append(b);self.events.append(e)
            self.taken.update(p[:2] for p in b.points)

    def run(self,stop=lambda:False,progress=lambda *_:None):
        block=max(1,round(.27/self.step))
        for i in range(0,self.n,block):
            if stop():raise InterruptedError()
            progress(.82*i/self.n)
            pool=[]
            if fastfit.match:self.batch=fastfit.Batch(self,i,block)
            for frame in range(i,min(i+block,self.n)):
                if self.frames[frame]:
                    pool.extend(self.proposals(frame))
            self.batch=None
            pool.sort(key=lambda a:a.rank-.08*(self.clock[a.seed.frame]-self.clock[i]),reverse=True)
            for arc in pool:
                seed=arc.seed
                if (seed.frame,seed.idx) in self.taken:continue
                if sum(p[:2] in self.taken for p in arc.points)>.30*len(arc.points):continue
                a=self.extend(arc)
                if a is None:continue
                e=self.resolve(a)
                if e is None:continue
                self.arcs.append(a)
                self.events.append(e)
                self.taken.update(p[:2] for p in a.points)
        self.refine_origins()
        progress(.82)
        self.recover(stop)
        progress(.87)
        self.recover(stop,hidden=True)
        progress(.92)
        reassociate(self,stop,lambda f:progress(.92+.08*f))
        return sorted(self.events,key=lambda e:e['time'])


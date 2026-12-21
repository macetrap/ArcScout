"""Reduce neural checks in quiet play. Pixel and motion search always run."""
from collections import deque


class Activity:
    """Ready the model for even a single release, including the rim arrival.

    Look for a fast ascent in a bumper-relative rectangle, measuring speed
    in local ball diameters. This is a scheduling hint only. No observation
    can become a shot without passing the normal trajectory checks.
    """
    def __init__(self,zones,period,interval):
        self.active=.85
        self.last=-1.
        self.history=deque()
        self.saved=0
        self.samples=[]
        for zone in zones:
            for r in zone.robots:
                h=zone.hubs[r.side]
                self.samples.append((r,h[1],zone.override or h[2]*.133))
        # Inspect at least ~10 times per second while idle. Budget for
        # quantization to the next scheduled inference opportunity.
        self.idle=max(.06,.11-.52*period*interval)

    def due(self,t):
        if t<=self.active or t-self.last>=self.idle:
            self.last=t
            return True
        self.saved+=1
        return False

    def observe(self,t,aerial):
        while self.history and t-self.history[0][0]>.112:
            self.history.popleft()
        if self.active-t>.45:return
        fresh=[]
        for r,top,d in self.samples:
            if r.pending:continue
            width=max(.9*r.base,r.w)
            points=[(x,y) for y,x,b,p in aerial
                    if .38*d<b<2.1*d and .20*width<r.y-y<2.15*width
                    and abs(x-r.x)<1.21*width and y>top-4*d]
            if points:fresh.append((r,d,points))
        for prev,prior in self.history:
            dt=t-prev
            if dt<.054:continue
            for robot,d,now in fresh:
                for r,_,old in prior:
                    if r is not robot:continue
                    lo=max(2.25,dt*20)*d
                    hi=(.8+104*dt)*d
                    dx=(.71+dt*43)*d
                    for x,y in now:
                        if y>r.y-.81*r.w:continue
                        for a,b in old:
                            if b<r.y-r.w*1.34 or abs(a-r.x)>.82*r.w:continue
                            if not (lo<b-y<hi and abs(x-a)<dx):continue
                            if any(abs(x-u)<.68*d and abs(y-v)<.85*d for u,v in old):continue
                            if any(abs(a-u)<.68*d and abs(b-v)<.85*d for u,v in now):continue
                            # A second floor ball nearby can look like a
                            # jump. Require continuity at an intervening time.
                            for z,between in self.history:
                                f=(z-prev)/dt
                                if not .22<=f<=.78:continue
                                u=a+f*(x-a)
                                v=b+f*(y-b)
                                if any((u-c)**2+(v-e)**2<(.36*d)**2 and
                                      b-e>16*(z-prev)*d and e-y>16*(t-z)*d
                                      for q,_,mid in between if q is r for c,e in mid):
                                    self.active=t+1.32
                                    self.history.clear()
                                    return
        if fresh:self.history.append((t,fresh))


"""Independent local scales for a camera looking across both HUBs."""
import math
import cv2 as cv
import numpy as np
from detectors import BallFinder
from distant import FaintFuel
from arcfit import Search


def scales(hubs,manual):
    """Calibrate a manual sample to the nearest projected opening, then
    preserve the camera's relative scale at the opposite end of the field.
    """
    widths=[h[2] for h in hubs.values()]
    if max(widths) < 1.28*min(widths):
        return [(hubs,manual)]
    anchor=min(widths,key=lambda w:abs(math.log(manual/(w*.133)))) if manual else None
    return [({side:h},manual*h[2]/anchor if anchor else 0.)
            for side,h in sorted(hubs.items(),key=lambda kv:-kv[1][2])]


class FocusChecks:
    """Use the detector's input pixels on the distant end of a wide shot.

    Full-view checks retain their original cadence when a nearer side is
    present. In views containing only small FUEL, alternate wide and close
    images. The motion analysis still sees every processed frame.
    """
    def __init__(self,zones,W,H):
        self.whole=any(z.diam>=W*.0068 for z in zones)
        self.targets=[(z,h,r) for z in zones if z.diam<W*.0068
                      for side,h in z.hubs.items() for r in z.robots if r.side==side]
        self.W,self.H=W,H
        self.count=self.crops=0
        self.last=-1.

    def choose(self,t):
        self.count+=1
        if not self.targets:return None
        if self.whole:
            if t-self.last<.09:return None
        elif self.count%2==0:return None
        z,(u,v,_,_),r=self.targets[self.crops%len(self.targets)]
        self.crops+=1
        self.last=t
        tw=min(self.W,max(208,round(90*z.diam)))
        th=min(self.H,round(.61*tw))
        cx=(r.x+u)*.5
        cy=(r.y+v-15*z.diam)*.5
        x=max(0,min(self.W-tw,round(cx-.5*tw)))
        y=max(0,min(self.H-th,round(cy-.5*th)))
        return (x,y,tw,th)

    def detect(self,net,frame,source,area):
        if area is None:return net.detect(frame)
        x,y,w,h=area
        H,W=source.shape[:2]
        l,r=round(x*W/self.W),round((x+w)*W/self.W)
        a,b=round(y*H/self.H),round((y+h)*H/self.H)
        local=net.detect(source[a:b,l:r])
        points=[((l+u)*self.W/W,(a+v)*self.H/H,d*self.W/W,p) for u,v,d,p in local]
        if self.whole:
            points=net.detect(frame)+points
        return points


class FlightZone:
    def __init__(self,hubs,robots,override,config):
        self.hubs=hubs
        self.robots=[r for r in robots if r.side in hubs]
        self.override=override
        self.diam=override or float(np.median([v[2] for v in hubs.values()]))*.137
        self.region=None
        self.zoom=2 if self.diam<4.0 else 1
        self.finder=BallFinder(self.diam*self.zoom,config)
        self.faint=FaintFuel(self.diam) if self.diam<=11.5 else None

    def measure(self,im,frame,hsv,neural,t,lock):
        H,W=frame.shape[:2]
        hubs,robots,region,zoom,finder=self.hubs,self.robots,self.region,self.zoom,self.finder
        # Reuse a padded area until a selected robot nears its boundary.
        # This avoids running morphology and motion analysis over the entire
        # background at broadcast resolution, while retaining full-size pixels.
        left=min(min(r.x-1.08*r.base for r in robots),min(x-1.32*w for x,y,w,h in hubs.values()))
        right=max(max(r.x+1.08*r.base for r in robots),max(x+1.32*w for x,y,w,h in hubs.values()))
        top=min(y-3.35*w for x,y,w,h in hubs.values())
        bottom=max(max(r.y+.06*r.base for r in robots),max(y+.58*w for x,y,w,h in hubs.values()))
        inside=(max(0,int(left)),max(0,int(top)),min(W,round(right)),min(H,round(bottom)))
        if (not region or region[0]>inside[0] or region[1]>inside[1] or region[2]<inside[2] or region[3]<inside[3]):
            padding=round(max(r.base for r in robots)*.72)
            region=(max(0,inside[0]-padding),inside[1],min(W,inside[2]+padding),min(H,inside[3]+padding))
            self.region=region
            finder.past.clear()
        x0,y0,x1,y1=region
        def local():
            points=neural.result() if neural else ()
            return [((x-x0)*zoom,(y-y0)*zoom,d*zoom,p) for x,y,d,p in points
                    if x0<=x<x1 and y0<=y<y1]
        window=frame[y0:y1,x0:x1]
        if zoom>1:
            # Use original source pixels when analysis scaled a wide view.
            # The stabilized image already has its own coordinate system.
            if not lock and im.shape[1]>W:
                window=cv.warpAffine(im,np.array([[im.shape[1]/(W*zoom),0.,(x0+.5/zoom)*im.shape[1]/W-.5],
                        [0.,im.shape[0]/(H*zoom),(y0+.5/zoom)*im.shape[0]/H-.5]]),
                        ((x1-x0)*zoom,(y1-y0)*zoom),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)
            else:
                window=cv.resize(window,None,fx=zoom,fy=zoom,interpolation=cv.INTER_LINEAR)
            windowHSV=cv.cvtColor(window,cv.COLOR_BGR2HSV)
        else:windowHSV=hsv[y0:y1,x0:x1]
        pts,active=finder.find(window,windowHSV,local,None,t=t)
        aerial=[];support=[]
        for j,(x,y,d,p) in enumerate(pts):
            if zoom>1:x/=zoom;y/=zoom;d/=zoom
            x+=x0;y+=y0
            if y>inside[3] or not inside[0]<=x<inside[2]:continue
            expected=self.override or min(hubs.values(),key=lambda h:abs(h[0]-x))[2]*.133
            if not .39*expected<d<2.1*expected:continue
            if active[j]:
                aerial.append((y,x,d,p))
            elif not finder.duplicate and (p>=.13 or .60*expected<d<1.42*expected):
                # A second ball can cover exactly the pixels the first ball
                # just vacated. Keep these observations near and above the
                # opening for confirming arcs, never for starting a shot.
                if any(y<=cy+max(2*expected,h) for _,cy,_,h in hubs.values()):
                    support.append((y,x,d,p))
        if self.faint and not finder.duplicate:
            self.faint.supplement(frame,region,inside,t,aerial,support)
        return aerial,support


def collect(zones,im,frame,hsv,neural,t,lock):
    """Union measurements from overlapping windows by position. Only merge
    across scales. Two touching balls from one window remain independent.
    """
    aerial,support=zones[0].measure(im,frame,hsv,neural,t,lock)
    if len(zones)==1:return aerial,support
    zone=zones[1]
    other,extra=zone.measure(im,frame,hsv,neural,t,lock)
    a,b=zones[0].region,zone.region
    if a[2]<=b[0] or a[0]>=b[2] or a[3]<=b[1] or a[1]>=b[3]:
        return aerial+other,support+extra
    # Every point in the second window may match one previous sighting.
    # Keep moving evidence over passive sightings and the more confident
    # center on ties, even when one ball is magnified.
    combined=aerial+support
    n=len(aerial)
    cell=max(4,round(zones[0].diam*1.4))
    grid={}
    for i,(y,x,d,p) in enumerate(combined):
        grid.setdefault((int(x//cell),int(y//cell)),[]).append(i)
    for is_active,points in [(True,other),(False,extra)]:
        for pt in points:
            y,x,d,p=pt
            u,v=int(x//cell),int(y//cell)
            best=None
            for cx in range(u-1,u+2):
                for cy in range(v-1,v+2):
                    for k in grid.get((cx,cy),()):
                        q=combined[k]
                        if q is None:continue
                        e=(x-q[1])**2+(y-q[0])**2
                        if e<(.31*(d+q[2]))**2 and (best is None or e<best[0]):
                            best=e,k
            if best is not None:
                k=best[1]
                if (k<n,combined[k][3]) >= (is_active,p):continue
                combined[k]=None
            (aerial if is_active else support).append(pt)
    return ([q for q in combined[:n] if q]+aerial[n:],
            [q for q in combined[n:] if q]+support[len(combined)-n:])


def trace(zones,observations,dimensions,tracks,sides,fps,throats,stop,progress):
    # Both teams draw from the same observation pool. Once a flight uses a
    # sample it cannot become part of a second flight at a different scale.
    flights=[]
    claimed=set()
    for i,zone in enumerate(zones):
        selected={k:v for k,v in tracks.items() if sides[k] in zone.hubs}
        search=Search(observations,dimensions,selected,zone.hubs,
                      {k:sides[k] for k in selected},fps,zone.override,throats)
        search.taken=claimed
        flights.extend(search.run(stop,lambda part:progress((i+part)/len(zones))))
    return flights,observations.confirm(claimed)

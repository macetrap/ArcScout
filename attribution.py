"""Evidence for same-alliance bumpers outside the user's selected teams."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import hypot
from statistics import median

import cv2 as cv
import numpy as np


class Neighbors:
    """A short, sparse history of nearby, numbered-looking strips of bumper.

    This never acquires a new team or moves a selected team's box. It only
    checks a doubtful launch for evidence of another visible source.
    """
    def __init__(self):
        self.sightings=defaultdict(list)
        self.last=-1.

    def observe(self,hsv,robots,t,mask_for):
        if t-self.last<.083:return
        self.last=t
        H,W=hsv.shape[:2]
        for side in {r.side for r in robots}:
            group=[r for r in robots if r.side==side and not r.pending and r.quality>.12]
            if len(group)>=3:continue
            frame=[]
            for r in group:
                scale=max(.90*r.base,r.w)
                x0=max(0,int(r.x-2.1*scale));x1=min(W,round(r.x+2.1*scale))
                y0=max(0,int(r.y-1.9*scale));y1=min(H,round(r.y+.9*scale))
                if x1<=x0 or y1<=y0:continue
                roi=hsv[y0:y1,x0:x1]
                mask=mask_for(roi,side)
                kernel=np.ones((3,max(3,round(.09*scale))),np.uint8)
                mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,kernel)
                for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
                    a,b,w,h=cv.boundingRect(c)
                    if not .54*scale<w<1.46*scale or not 2.05*h<w<7.7*h:continue
                    if a==0 or b==0 or a+w==x1-x0 or b+h==y1-y0:continue
                    x,y=x0+a+w/2,y0+b+h/2
                    if any(abs(g.x-x)<.61*max(g.w,w) and abs(g.y-y)<.43*max(g.w,w) for g in group):continue
                    if any(hypot(cx-x,cy-y)<.36*w for cx,cy,_ in frame):continue
                    if cv.contourArea(c)<.33*w*h:continue
                    # White digits are useful corroboration of a red/blue
                    # shape. A field wall or T-shirt alone is not enough.
                    white=cv.inRange(roi[b:b+h,a:a+w],(0,0,110),(179,98,255))
                    if not .029*w*h<cv.countNonZero(white)<.34*w*h:continue
                    frame.append((x,y,w))
            if frame:self.sightings[side].append((t,frame))

    def other(self,side,t,x,y,cx,cy,size):
        """Withhold only launches much closer to a persistent second bumper."""
        dx,dy=(x-cx)/size,(cy-y)/size
        own=hypot(dx,.84*(dy-.64))
        if own<.66 or dy<.97:return None
        rows=self.sightings.get(side)
        if not rows:return None
        choices=[]
        for u,frame in rows[bisect_left(rows,(t-.225,)):bisect_right(rows,(t+.225,))]:
            for px,py,w in frame:
                if not .5*size<w<1.54*size:continue
                a,b=(x-px)/w,(py-y)/w
                if not .16<b<1.11:continue
                cost=hypot(a,.84*(b-.58))
                if cost<.57 and cost+.21<own:choices.append((u,px,py,w,cost))
        # Several detections in one frame cannot establish persistence.
        for u,px,py,w,_ in sorted(choices,key=lambda p:abs(t-p[0])):
            if abs(u-t)>.095:break
            near=[p for p in choices if hypot(px-p[1],py-p[2])<.29*w and .71*w<p[3]<1.4*w]
            times={p[0] for p in near}
            if len(times)>=3 and max(times)-min(times)>=.155 and median(p[4] for p in near)+.245<own:
                return px,py,w
        return None

    def separate(self,events,tracks,sides,W,H):
        kept=[];other=[]
        for event in events:
            team=event['team']
            series=tracks[team]
            t,x,y=event['path'][0]
            j=bisect_left(series,[t-.00055])
            _,cx,cy,w,_,_=series[min(j,len(series)-1)]
            pos=self.other(sides[team],t,x*W,y*H,cx*W,cy*H,max(.9*series[0][3],w)*W)
            if not pos:
                kept.append(event)
            else:
                a,b,d=pos
                other.append(dict(team=team,time=event['time'],end=event['end'],path=event['path'],
                                  reason='Closer to another bumper',
                                  bumper=[round(a/W,5),round(b/H,5),round(d/W,5)]))
        return kept,other


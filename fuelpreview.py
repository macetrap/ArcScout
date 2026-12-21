"""High-resolution single-frame FUEL inspection before a scouting run."""
import math
import cv2 as cv
import numpy as np
from detectors import BallFinder
from flightzone import scales
from recognition import model


def yellow_mask(hsv,config):
    if not config.get('fuelColor'):
        return cv.inRange(hsv,(13,47,72),(46,255,255))
    calibrated=BallFinder(8,config)
    return cv.inRange(hsv,calibrated.low,calibrated.high)


def small_size(mask):
    """Only guess from color when there is no opening or measured ball.
    Reject single-pixel noise, long lettering and broad background patches.
    """
    sizes=[]
    limit=mask.shape[1]*.014
    for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv.boundingRect(c)
        if 2<=min(w,h) and max(w,h)<=min(limit,1.65*min(w,h)) and cv.contourArea(c)>.27*w*h:
            sizes.append(.5*(w+h))
    if len(sizes)>=5:return float(np.percentile(sizes,65))


def tiles(mask,d):
    """Overlap adjacent windows so a ball on a seam is seen in full.
    Include the frame edges exactly and bound the work for 4K or portrait.
    """
    h,w=mask.shape
    tw=min(w,max(round(d*124),320,round(w*.17),round(h*.28)))
    th=min(h,max(round(tw*.60),round(h*.16)))
    step=max(.55,.94-2.9*d/tw)
    for x in np.linspace(0,w-tw,math.ceil((w-tw)/(tw*step))+1,dtype=int):
        for y in np.linspace(0,h-th,math.ceil((h-th)/(th*step))+1,dtype=int):
            if cv.countNonZero(mask[y:y+th,x:x+tw])>=max(3,d*d*.23):
                yield int(x),int(y),tw,th


def preview_fuel(jpeg,cfg,net):
    frame=cv.imdecode(np.frombuffer(jpeg,dtype=np.uint8),cv.IMREAD_COLOR)
    if frame is None:raise ValueError('Wait for the video frame to load.')
    h,w=frame.shape[:2]
    hsv=cv.cvtColor(frame,cv.COLOR_BGR2HSV)
    secondary=model('fuel-detector-960')
    manual=cfg.get('ballWidth',0)*w
    hubs={k:(x*w,y*h,a*w,b*h) for k,(x,y,a,b) in cfg['hubs'].items()}
    def full():
        neural=net.detect(frame)
        if secondary:
            neural=[p for p in neural if p[3]>=.18]+secondary.detect(frame,.18)
        return neural
    whole=mask=None
    if hubs:
        sizes=[d or float(np.median([v[2] for v in group.values()]))*.133
               for group,d in scales(hubs,manual)]
    elif manual:
        sizes=[manual]
    else:
        whole=full()
        widths=[p[2] for p in whole if p[3]>.35]
        if len(widths)<3:
            mask=yellow_mask(hsv,cfg)
            small=small_size(mask)
        else:small=None
        sizes=[small or (float(np.median(widths)) if widths else w*.011)]
    found=[]
    regions=0
    for diam in sizes:
        if diam<w*.007:
            if mask is None:mask=yellow_mask(hsv,cfg)
            neural=[]
            for x,y,tw,th in tiles(mask,diam):
                roi=frame[y:y+th,x:x+tw]
                hits=net.detect(roi,.18)
                if secondary:hits+=secondary.detect(roi,.18)
                neural.extend((u+x,v+y,d,p) for u,v,d,p in hits)
                regions+=1
        else:
            if whole is None:whole=full()
            neural=whole
        finder=BallFinder(diam,cfg)
        pts,_=finder.find(frame,hsv,neural,None,True)
        same=[]
        for x,y,d,p in sorted(pts,key=lambda pt:-pt[3]):
            if not .38*diam<d<2.1*diam:continue
            if not p and (not .61*diam<d<1.53*diam or not cfg.get('fuelColor')):continue
            if not 0<=x<w or not 0<=y<h:continue
            if found and any((x-u)**2+(y-v)**2<(.35*(d+a))**2 for u,v,a,q in found):continue
            same.append((x,y,d,p))
            if len(same)>=550:break
        found.extend(same)
    found.sort(key=lambda pt:-pt[3])
    accepted=[[round(x/w,6),round(y/h,6),round(d/w,6),round(p,2)] for x,y,d,p in found[:550]]
    return {'points':accepted,'diameter':sizes[0]/w,'diameters':[d/w for d in sizes],
            'regions':regions,'engine':'DirectML' if net.gpu else 'CPU','models':2 if secondary else 1}


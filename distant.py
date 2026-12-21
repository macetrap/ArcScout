"""Recover compressed FUEL that has lost most of its yellow chroma."""
import cv2 as cv
import numpy as np


class FaintFuel:
    """Supplement yellow contours with moving peaks at the local ball size.

    Block compression blends a small ball with its background. The change in
    brightness is usually stronger than its absolute color. Require a local
    increase in yellow as well, and let the flight search check continuity.
    A tentative peak alone is never displayed or counted.
    """
    def __init__(self,diameter):
        self.d=max(2.5,diameter)
        size=2*max(1,round(.60*self.d))+1
        self.kernel=cv.getStructuringElement(cv.MORPH_ELLIPSE,(size,size))
        self.origin=None

    def measure(self,im,t,origin):
        b,g,r=cv.split(im)
        rg=cv.addWeighted(r,.5,g,.5,0)
        hue=cv.addWeighted(rg,1.,b,-1.,100.)
        if origin!=self.origin:
            self.origin=origin
            self.avg=rg.astype(np.float32)
            self.mean=hue.astype(np.float32)
            self.last=t
            return []
        dl=cv.subtract(rg,cv.convertScaleAbs(self.avg))
        dc=cv.subtract(hue,cv.convertScaleAbs(self.mean))
        w=min(.42,max(.052,(t-self.last)/.25))
        cv.accumulateWeighted(rg,self.avg,w)
        cv.accumulateWeighted(hue,self.mean,w)
        self.last=t
        def smooth(plane):
            return cv.GaussianBlur(plane,(0,0),self.d*.24,borderType=cv.BORDER_REPLICATE)
        core=smooth(cv.addWeighted(cv.min(dl,130),.62,dc,1.,0))
        sat=smooth(hue)
        color=smooth(dc)
        peaks=(core>=14)&(core==cv.dilate(core,self.kernel))&(sat>96)&((color>1)|(sat>127))
        y,x=np.nonzero(peaks)
        if not len(y):return []
        # Bound the work in clutter and avoid spending the trajectory budget
        # on spectators and light panels when a camera pans.
        z=np.argsort(-core[y,x].astype(np.int16))[:42]
        y,x=y[z],x[z]
        cx=core[y,x].astype(np.float32)
        H,W=rg.shape
        def adjust(a,b):
            a,b=a.astype(np.float32),b.astype(np.float32)
            return .5*(b-a)/np.maximum(2*cx-a-b,1)
        u=x+adjust(core[y,(x-1).clip(0)],core[y,(x+1).clip(0,W-1)])+.5
        v=y+adjust(core[(y-1).clip(0),x],core[(y+1).clip(0,H-1),x])+.5
        return zip(u.tolist(),v.tolist())

    def supplement(self,frame,region,inside,t,active,support):
        x0,y0,x1,y1=region
        candidates=self.measure(frame[y0:y1,x0:x1],t,region)
        d=self.d
        radius=(.62*d)**2
        added=[]
        for a,b in candidates:
            x,y=a+x0,b+y0
            if not (inside[0]<=x<inside[2] and y<=inside[3]):continue
            if any(abs(x-u)<.62*d and (u-x)**2+(v-y)**2<radius for v,u,_,_ in active):continue
            if any(abs(x-u)<.65*d and abs(y-v)<.65*d for v,u,_,_ in added):continue
            # Promote a coincident quiet sighting instead of keeping two
            # copies of one ball for different trajectories.
            found=None
            for i,(v,u,size,p) in enumerate(support):
                if (u-x)**2+(v-y)**2<radius:
                    found=i
                    break
            if found is not None:
                active.append(support.pop(found))
            else:
                added.append((y,x,d,-1.))
        active.extend(added)


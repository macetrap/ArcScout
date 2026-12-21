"""Compact FUEL observations for long videos and mobile playback.

Store frame times without quantizing them. Each observation is four signed
16-bit integers (x, y, diameter, score). The first three values are in
analysis pixels scaled by precision for small objects. A negative score
is a low-motion supporting observation. Decoding the layout only for the
displayed frame keeps phones from building millions of JS number objects.
"""
from array import array
from base64 import b64encode
import sys


class Samples:
    def __init__(self,precision=1):
        self.precision=precision
        self.clock=[]
        self.moving=[]
        self.tentative=array('H')
        self.rows=[]

    def append(self,row,tentative=0):
        self.clock.append(row[0])
        self.moving.append(sum(p>=0 for p in row[4::4]))
        self.tentative.append(tentative)
        data=row[1:]
        if self.precision!=1:
            data=[v if i%4==3 else round(v*self.precision) for i,v in enumerate(data)]
        try:
            self.rows.append(array('h',data))
        except OverflowError:
            # Preserve exact coordinates even for unusually tall inputs.
            self.rows.append(data)

    def confirm(self,claimed):
        """Keep low-contrast points in the video only on accepted flights.
        These are the last moving samples and precede low-motion support.
        """
        kept=0
        for i,count in enumerate(self.tentative):
            if not count:continue
            b=self.moving[i]
            row=self.rows[i]
            for k in range(b-1,b-count-1,-1):
                if (i,k) in claimed:
                    kept+=1
                else:
                    del row[k*4:k*4+4]
                    self.moving[i]-=1
            self.tentative[i]=0
        return kept

    def __len__(self):
        return len(self.clock)

    def __getitem__(self,i):
        if self.precision!=1:
            return [self.clock[i],*(v if j%4==3 else v/self.precision for j,v in enumerate(self.rows[i]))]
        return [self.clock[i],*self.rows[i]]

    def export(self,compact=False):
        if not compact:return list(self)
        encoded=[]
        for t,row in zip(self.clock,self.rows):
            if not isinstance(row,array) or row.itemsize!=2:
                encoded.append([t,*row])
                continue
            if sys.byteorder=='big':
                row=row[:]
                row.byteswap()
            encoded.append([t,b64encode(row).decode('ascii')])
        return encoded


class BackgroundFuel:
    """Video overlay only. None of these observations are flight seeds.

    Remember confident full-view detections between network calls, but require
    yellow pixels in the current image. Reuse an unchanged row to avoid sending
    thousands of identical lists of balls in a pile to a phone.
    """
    def __init__(self):
        self.previous={}
        self.changes=Samples()
        self.last=None

    def record(self,t,hsv,neural,observed,diameter,low,high,small=None):
        h,w=hsv.shape[:2]
        cell=max(4,int(diameter*1.25))
        occupied={}
        def add(x,y,d):
            occupied.setdefault((x//cell,y//cell),[]).append((x,y,d))
        def clear(x,y,d):
            a,b=int(x//cell),int(y//cell)
            for u in range(a-1,a+2):
                for v in range(b-1,b+2):
                    for px,py,pd in occupied.get((u,v),()):
                        if (x-px)**2+(y-py)**2 < (.40*(d+pd))**2:return False
            return True
        for j in range(1,len(observed),4):add(*observed[j:j+3])
        extra={}
        row=[]
        for x,y,d,p in neural:
            if p<.22 or not .38*(small or diameter)<d<2.1*diameter:continue
            x,y,d=round(x),round(y),round(d)
            if not 0<=x<w or not 0<=y<h or not clear(x,y,d):continue
            if p<.46:
                hue,sat,val=hsv[y,x]
                if not low[0]<=int(hue)<=high[0] or int(sat)<low[1] or int(val)<low[2]:continue
            add(x,y,d)
            extra[x,y,d]=t
        # Never paint a prediction where the current frame no longer agrees.
        for (x,y,d),stamp in self.previous.items():
            if t-stamp>.135 or not clear(x,y,d):continue
            hue,sat,val=hsv[y,x]
            if low[0]<=int(hue)<=high[0] and int(sat)>=low[1] and int(val)>=low[2]:
                extra[x,y,d]=stamp
                add(x,y,d)
        self.previous=extra
        for x,y,d in sorted(extra)[:350]:row.extend((x,y,d,0))
        if row!=self.last:
            self.changes.append([round(t,4),*row])
            self.last=row


class FrameWindow:
    """Normalize to ball diameters only inside the active time window."""
    def __init__(self,rows,diameter,capacity):
        self.data=rows
        self.d=diameter
        self.cache=[(-1,None)]*capacity

    def __len__(self):
        return len(self.data)

    def __getitem__(self,i):
        if i<0:i+=len(self.data)
        slot=i%len(self.cache)
        index,points=self.cache[slot]
        if index!=i:
            d=self.d
            row=self.data[i]
            points=[(row[j]/d,row[j+1]/d,row[j+2]/d,
                     (row[j+3] if row[j+3]>=0 else -1-row[j+3])*.01)
                    for j in range(1,len(row),4)]
            self.cache[slot]=(i,points)
        return points


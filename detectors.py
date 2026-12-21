"""Local ONNX inference and full-frame FUEL observations.

Network calls are serialized per session for DirectML. A failure of the
accelerator falls back to the same graph on CPU, including during a match.
"""
from collections import deque
import math
import os
from pathlib import Path
import sys
from threading import Lock
import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / 'models'
ACCEL = ROOT / ('.directml-' + sys.implementation.cache_tag)
if (ACCEL / 'onnxruntime').is_dir() and os.environ.get('ARCSCOUT_CPU') != '1':
    sys.path.insert(0, str(ACCEL))
try:
    import onnxruntime as ort
except (ImportError,OSError):
    # Keep CPU-only machines usable if the optional DirectML DLL can't load.
    if not sys.path or sys.path[0]!=str(ACCEL):raise
    sys.path.pop(0)
    for name in list(sys.modules):
        if name=='onnxruntime' or name.startswith('onnxruntime.'):
            sys.modules.pop(name,None)
    import onnxruntime as ort

def accelerated():
    return os.environ.get('ARCSCOUT_CPU')!='1' and 'DmlExecutionProvider' in ort.get_available_providers()

def model_path(name):
    path=MODELS/(name+'-half.onnx')
    return path if path.is_file() and os.environ.get('ARCSCOUT_BASIC')!='1' else None


class Network:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.gpu = accelerated()
        try:
            self.load()
        except Exception:
            if not self.gpu:
                raise
            self.gpu = False
            self.load()

    def load(self):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, min(5, (os.cpu_count() or 4)//2))
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.add_session_config_entry('session.intra_op.allow_spinning', '0')
        providers = ['CPUExecutionProvider']
        if self.gpu:
            opts.enable_mem_pattern = False
            providers.insert(0, 'DmlExecutionProvider')
        self.net = ort.InferenceSession(str(self.path), opts, providers=providers)
        self.gpu = 'DmlExecutionProvider' in self.net.get_providers()
        info = self.net.get_inputs()[0]
        self.input = info.name
        self.H, self.W = info.shape[2:]
        self.dtype = np.float16 if info.type == 'tensor(float16)' else np.float32

    def run(self, x):
        inputs=x if isinstance(x,dict) else {self.input:x}
        with self.lock:
            try:
                return self.net.run(None, inputs)[0]
            except Exception:
                if not self.gpu:
                    raise
                self.gpu = False
                self.load()
                return self.net.run(None, inputs)[0]

    def boxes(self, frame, thresholds, overlap):
        h,w = frame.shape[:2]
        s = min(self.W/w,self.H/h)
        a,b = round(w*s),round(h*s)
        dx,dy = (self.W-a)//2,(self.H-b)//2
        im = np.full((self.H,self.W,3),114,np.uint8)
        im[dy:dy+b,dx:dx+a] = cv.resize(frame,(a,b))
        arr = cv.dnn.blobFromImage(im,1/255.,swapRB=True)
        raw = self.run(arr.astype(self.dtype,copy=False))[0].T.astype(np.float32,copy=False)
        for j,threshold in thresholds.items():
            points = raw[raw[:,j+4]>threshold]
            if not len(points):
                continue
            xy = points[:,:4].copy()
            xy[:,:2] -= xy[:,2:]*.5
            ids = cv.dnn.NMSBoxes(xy.tolist(),points[:,j+4].tolist(),threshold,overlap)
            if not len(ids):
                continue
            pts = points[np.asarray(ids).ravel()]
            pts[:,0] -= dx
            pts[:,1] -= dy
            pts[:,:4] /= s
            yield j,pts


class FuelNet(Network):
    def __init__(self,path=None):
        if path is not None:
            super().__init__(path)
        else:
            alternate=model_path('fuel') if accelerated() else None
            if alternate:
                try:
                    super().__init__(alternate)
                    if self.gpu:return
                except Exception:pass
            super().__init__(ROOT/'fuel.onnx')

    def detect(self,frame,threshold=.08):
        for _,pts in self.boxes(frame,{0:threshold},.50):
            pts[:,2] = (pts[:,2]+pts[:,3])*.5
            return pts[:,[0,1,2,4]].tolist()
        return []


class BallFinder:
    """Separate touching pieces, and retain faint or almost stationary detections.

    Motion is used to seed new tracks. Previously flying pieces remain eligible
    even when there is very little motion at the top of an arc. The independent
    full-frame network can recover discolored balls and balls in front of a net.
    """
    def __init__(self,diam,config=None):
        config = config or {}
        self.diam = max(3.,float(diam))
        self.low = (16,56,75)
        self.high = (43,255,255)
        self.sample = config.get('fuelColor')
        if self.sample:
            h,s,v = self.sample
            self.low = (max(7,min(14,int(h)-6)),max(22,min(44,int(s*.5))),max(42,min(66,int(v*.55))))
            self.high = (min(56,max(43,int(h)+6)),255,255)
        self.past = deque(maxlen=18)
        self.duplicate = False
        self.previous_change = 0
        self.r = max(1,int(self.diam*.24))
        self.kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*self.r+1,2*self.r+1))
        self.small = np.ones((3,3),np.uint8)
        self.grid = max(5,int(self.diam*1.4))
        self.calibrated = bool(self.sample)

    def calibrate(self,hsv,neural):
        """Use the model's confident centers to estimate local saturation.

        Only hues within the expected FUEL range can broaden the initial
        mask. A user sample takes precedence on unusual camera white balance.
        """
        h,w=hsv.shape[:2]
        colors=[(int(y),int(x)) for x,y,d,p in neural
                if .44*self.diam<d<1.9*self.diam and p>.40 and 0<=x<w and 0<=y<h]
        if len(colors)<3:return
        colors=np.asarray(colors,dtype=np.int32)
        values=hsv[colors[:,0],colors[:,1]]
        values=values[(values[:,0]>=13)&(values[:,0]<=48)&(values[:,1]>20)&(values[:,2]>=56)]
        if len(values)<3:return
        hue,saturation,brightness=np.median(values,axis=0)
        if saturation<105:
            self.low=(max(12,min(16,int(hue)-12)),max(21,int(saturation*.43)),max(45,min(75,int(brightness*.46))))
            self.high=(min(52,max(43,int(hue)+13)),255,255)
        self.calibrated=True

    def changes(self,frame,mask,t):
        gray = cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        # Use a short *time* baseline so that 120 fps and 24 fps both keep apexes.
        while len(self.past)>1 and self.past[1][0] <= t-.066:
            self.past.popleft()
        if self.past:
            delta = cv.absdiff(self.past[-1][1],gray)
            change = cv.countNonZero(cv.compare(delta,22,cv.CMP_GT))
            self.duplicate = (change<.00035*gray.size and change<.095*self.previous_change) or change<4
            if not self.duplicate:
                self.previous_change = change
            _,before,oldmask = self.past[0]
            changed = cv.subtract(mask,oldmask)
            bright = cv.subtract(gray,before)
            # A ball may replace another in the very same pixels after ~67 ms
            # at 15 BPS. Contrast both short and longer, independent intervals.
            if len(self.past)>1:
                bright = cv.max(bright,cv.subtract(gray,self.past[-1][1]))
                changed = cv.bitwise_or(changed,cv.subtract(mask,self.past[-1][2]))
            # Prefer newly exposed yellow area to a difference anywhere in a
            # bounding rectangle. Carpet piles and fabrics jitter under compression.
            change = cv.bitwise_or(changed,cv.bitwise_and(mask,cv.compare(bright,42,cv.CMP_GT)))
            # Only tens of small rectangles are queried in a typical HD
            # frame. Count their binary pixels directly, avoiding a full
            # 32-bit summed-area image on every frame.
        else:
            change = None
        self.past.append((t,gray,mask))
        return change

    def split(self,roi,x,y):
        diameter = self.diam
        dt = cv.distanceTransform(cv.copyMakeBorder(roi,1,1,1,1,cv.BORDER_CONSTANT,value=0),cv.DIST_L2,5)[1:-1,1:-1]
        yy,xx = np.where((dt==cv.dilate(dt,self.kernel)) & (dt>=max(1.6,diameter*.19)))
        cores = []
        for i in np.argsort(-dt[yy,xx])[:64]:
            u,v = int(xx[i]),int(yy[i])
            radius = float(dt[v,u])
            if radius>1.11*diameter:
                continue
            if any((u-a)**2+(v-b)**2 < max(.65*diameter,.71*(radius+c))**2 for a,b,c in cores):
                continue
            cores.append((u,v,radius))
        return [(x+u+.5,y+v+.5,2*z) for u,v,z in cores]

    def find(self,frame,hsv,neural,zone,preview=False,t=0.):
        H,W = hsv.shape[:2]
        if not self.calibrated:
            if callable(neural):neural=neural()
            if neural:self.calibrate(hsv,neural)
        diameter = self.diam
        dmin,dmax = max(2.5,.29*diameter),diameter*2.26
        mask = cv.inRange(hsv,self.low,self.high)
        # Fill single-line gaps from interlaced video without growing the outline.
        if diameter>=12:
            mask = cv.morphologyEx(mask,cv.MORPH_CLOSE,self.small[:,:1])
        change = self.changes(frame,mask,t)
        # Only analyze areas reachable from a selected bumper or a flying track.
        if zone is None:
            top,left,right,bottom = 0,0,W,H
        else:
            left,top,right,bottom = zone
        def moved(x,y,w,h):
            if change is None:
                return True
            x0 = max(0,int(x-w*.5))
            y0 = max(0,int(y-h*.5))
            x1 = min(W,int(x+w*.5+.999))
            y1 = min(H,int(y+h*.5+.999))
            return cv.countNonZero(change[y0:y1,x0:x1])>max(1.,.087*w*h)

        pts = []
        active = []
        buckets = {}
        def push(x,y,d,p,moving):
            k = len(pts)
            pts.append([x,y,d,p])
            active.append(moving)
            buckets.setdefault((int(x/self.grid),int(y/self.grid)),[]).append(k)

        contours = cv.findContours(mask[top:bottom,left:right],cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE,offset=(left,top))[0]
        for c in contours:
            x,y,w,h = cv.boundingRect(c)
            short = min(w,h)
            long = max(w,h)
            if long<dmin or short<max(2.,dmin*.45) or long>diameter*13:
                continue
            cx,cy = x+w*.5,y+h*.5
            motion = moved(cx,cy,w,h)
            if not motion and not preview and long>diameter*1.4:
                continue
            if long>1.22*diameter and short>.36*diameter:
                cores = self.split(mask[y:y+h,x:x+w],x,y)
                if len(cores)>=2 or (cores and long>dmax):
                    for a,b,d in cores:
                        push(a,b,d,0.,motion and moved(a,b,d,d))
                    continue
            if long>dmax or short<.38*long or cv.contourArea(c)<.30*w*h:
                continue
            # A little chromatic noise is common in shadows. Require either
            # a yellow core or an independent network observation.
            pixel = hsv[int(cy),int(cx)]
            if not self.sample and (pixel[0]<self.low[0] or pixel[0]>self.high[0] or pixel[1]<self.low[1] or pixel[2]<self.low[2]):
                if not motion or short<.58*diameter:
                    continue
            push(cx,cy,(w+h)*.5,0.,motion)

        # The model runs concurrently with the independent pixel work.
        if callable(neural):neural=neural()
        for x,y,d,p in neural:
            if not (left<=x<right and top<=y<bottom and dmin*.82<d<2.6*diameter):
                continue
            gx,gy = int(x/self.grid),int(y/self.grid)
            best = None
            err = (.81*d)**2
            for i in (gx-1,gx,gx+1):
                for j in (gy-1,gy,gy+1):
                    for k in buckets.get((i,j),()):
                        a,b,size,prob = pts[k]
                        e = (a-x)**2+(b-y)**2
                        if e<err and e<(.50*(size+d))**2:
                            best,err = k,e
            if best is not None:
                q = pts[best]
                if p>q[3]:
                    # Keep sub-pixel component centers on well-defined pieces.
                    if q[2]/d>1.55 or q[2]/d<.58:
                        q[:3] = [x,y,d]
                    q[3] = p
            elif p>.098 or moved(x,y,d,d):
                push(x,y,d,p,moved(x,y,d,d))
        return pts,active


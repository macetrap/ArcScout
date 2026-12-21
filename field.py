"""REBUILT camera registration in WPILib's blue-origin field coordinates (metres)."""
from pathlib import Path
import json, math
import cv2 as cv
import numpy as np

HUB_TAGS={'red':{2,3,4,5,8,9,10,11},'blue':{18,19,20,21,24,25,26,27}}

def layout(kind):
    if kind not in ('welded','andymark'): raise ValueError('Unknown field type.')
    data=json.loads(Path(__file__).with_name('2026-rebuilt-'+kind+'.json').read_text())
    tags={}
    for tag in data['tags']:
        p=tag['pose']
        xyz=np.array([p['translation'][k] for k in 'xyz'])
        q=p['rotation']['quaternion']
        yaw=2*math.atan2(q['Z'],q['W'])
        # Viewed from the front, tag-local +Y points right in image coordinates.
        right=np.array([-math.sin(yaw),math.cos(yaw),0.])*.08255
        up=np.array([0.,0.,.08255])
        tags[tag['ID']]=np.array([xyz-right+up,xyz+right+up,xyz+right-up,xyz-right-up])
    L,B=data['field']['length'],data['field']['width']
    hubs={side:np.mean([tags[k].mean(axis=0) for k in ids],axis=0)[:2] for side,ids in
          [('red',[2,4,5,10]),('blue',[18,20,21,26])]}
    return tags,L,B,hubs

def camera(obj,img,w,h):
    """Search focal length and reject upside-down, behind-camera and large-residual fits."""
    best=None
    planar=np.linalg.matrix_rank(obj-obj.mean(axis=0),tol=1e-5)<3
    def focal_lengths():
        yield from np.geomspace(w*.36,w*3.4,50)
        if best:
            f0=np.linalg.norm(best[2][0,:3]-w/2*best[2][2,:3])
            yield from np.linspace(.97*f0,1.03*f0,31)
    for f in focal_lengths():
        k=np.array([[f,0.,w/2],[0.,f,h/2],[0.,0.,1.]])
        try:
            flag=cv.SOLVEPNP_ITERATIVE if planar else cv.SOLVEPNP_SQPNP
            ok,r,t=cv.solvePnP(obj,img,k,None,flags=flag)
            if not ok:continue
            r,t=cv.solvePnPRefineLM(obj,img,k,None,r,t)
            R=cv.Rodrigues(r)[0];pos=(-R.T@t).ravel()
            if pos[2]<.3 or pos[2]>40 or np.min((obj@R.T)[:,2]+t[2,0])<.25: continue
            err=np.linalg.norm(cv.projectPoints(obj,r,t,k,None)[0].reshape(-1,2)-img,axis=1)
            rms=float(np.sqrt(np.mean(err**2)))
            score=rms+.04*abs(math.log(f/w))
            if best is None or score<best[0]:best=(score,rms,k@np.column_stack([R,t]))
        except cv.error:continue
    if best is None or best[1]>max(4.,w*.004):raise ValueError('Could not fit this view. Check the four corners or mark the HUBs directly.')
    return best[1:]

def solve(kind,w,h,correspondences=None,points=None,left='blue'):
    tags,L,B,hubs=layout(kind)
    ground=np.array([[0.,0.,0.],[L,0.,0.],[L,B,0.],[0.,B,0.]])
    local=None
    used=[]
    if points is not None:
        img=np.array(points,dtype=float)*[w,h]
        if img.shape!=(4,2) or not np.isfinite(img).all() or not cv.isContourConvex(img.astype('float32')) or cv.contourArea(img.astype('float32'))>.99*w*h or cv.contourArea(img.astype('float32'),oriented=True)>-.04*w*h:raise ValueError('Click near left, near right, far right, then far left, around the edge of the carpet.')
        obj=ground if left=='blue' else np.roll(ground,2,axis=0)
        rms,P=camera(obj,img,w,h)
    else:
        if len(correspondences)<2:raise ValueError('Two or more separated tags are needed.')
        # OpenCV orders corners relative to the printed code. The 36h11
        # codes on the actual structures can be rotated 180 degrees relative
        # to an OpenCV-generated chart. Use the physical, upright face.
        corr={}
        for key,box in correspondences.items():
            y=np.asarray(box)[:,1]
            corr[key]=np.roll(box,2,axis=0) if y[:2].mean()>y[2:].mean() else box
        def estimate(ids):
            obj=np.concatenate([tags[k] for k in ids])
            img=np.concatenate([corr[k] for k in ids]).astype(float)
            isolated=next((side for side,group in HUB_TAGS.items() if set(ids)<=group),None)
            span=np.ptp(img,axis=0).max()
            if span<(.024 if isolated else .075)*w:raise ValueError('Tags are too close together for a reliable fit.')
            rms,P=camera(obj,img,w,h)
            if isolated and rms>max(2.,w*.0025):raise ValueError('HUB location is uncertain.')
            return rms,P,isolated
        used=list(corr)
        try:
            rms,P,local=estimate(used)
        except ValueError:
            # A bad corner, distorted edge tag or misplaced structure can
            # dominate all other correspondences. Drop whole tags, never
            # individual corners, and choose the best well-supported fit.
            choices=[]
            trials=[[j for j in used if j!=k] for k in used] if len(used)>=4 else []
            trials.extend([j for j in used if j in group] for group in HUB_TAGS.values())
            for ids in trials:
                if len(ids)<2 or len(ids)==len(corr):continue
                try:
                    err,mat,only=estimate(ids)
                    choices.append((err,mat,only,ids))
                except (ValueError,np.linalg.LinAlgError):continue
            if not choices:raise
            rms,P,local,used=min(choices,key=lambda v:(v[2] is not None,-len(v[3]),v[0]))
    return projection(kind,w,h,P,rms,used,local,'corners' if points is not None else 'tags')


def projection(kind,w,h,P,rms,used,local,method,lens=None,valid=None):
    _,L,B,hubs=layout(kind)
    ground=np.array([[0.,0.,0.],[L,0.,0.],[L,B,0.],[0.,B,0.]])
    def project(pts):
        a=np.array(pts).reshape(-1,3)
        uv=a@P[:,:3].T+P[:,3]
        if (uv[:,2]<=.02).any():return None
        xy=uv[:,:2]/uv[:,2:]
        if lens:
            f,k=lens
            center=np.array([w*.5,h*.5])
            delta=xy-center
            ratio=k*(delta**2).sum(axis=1,keepdims=True)/((f*w)**2)
            if np.any(ratio<-.31):return None
            xy+=delta*ratio
        return (xy/[w,h]).round(6).tolist()
    lines=[]
    for a,b in list(zip(ground,np.roll(ground,1,axis=0)))+[(np.array([L/2,0.,0.]),np.array([L/2,B,0.]))]:
        pts=project(np.linspace(a,b,15) if lens else [a,b])
        if pts:lines.append(pts)
    rims={};boxes={};throats={}
    for side,(x,y) in hubs.items():
        if (local and side!=local) or (valid is not None and side not in valid):continue
        pts=project([[x+.604*math.cos(i*math.pi/3),y+.604*math.sin(i*math.pi/3),1.8288] for i in range(6)])
        if not pts:continue
        lo=np.min(pts,axis=0);hi=np.max(pts,axis=0)
        if np.any(lo<0) or np.any(hi>1) or (hi-lo)[0]<.012:continue
        if hi[1]-lo[1]<.008:
            cy=(hi[1]+lo[1])/2;lo[1]=cy-.004;hi[1]=cy+.004
        boxes[side]=[float(a) for a in [*lo,*(hi-lo)]]
        rims[side]=pts
        # The top of the clear funnel and the narrower exit below it are
        # distinct planes. A ball can remain visible inside the funnel.
        lower=project([[x,y,1.42]])
        if lower and all(0<=q<=1 for q in lower[0]):throats[side]=lower[0]
    # Undo the projection at bumper height, independently of the elevated rims.
    H=P[:,[0,1,3]].copy()
    H[:,2]+=P[:,2]*.13
    return dict(lines=[] if local else lines,rims=rims,hubs=boxes,throats=throats,error=round(rms,2),field=[L,B],
        used=used,local=local,ground=None if local else (np.linalg.inv(H)@np.diag([w,h,1.])).tolist(),
        method=method,lens=None if not lens else [float(lens[0]),float(lens[1]),h/w])

def scan(encoded,kind,*,allow_model=True):
    im=cv.imdecode(np.frombuffer(encoded,dtype=np.uint8),cv.IMREAD_GRAYSCALE)
    if im is None:raise ValueError('Select a readable video frame.')
    h,w=im.shape
    param=cv.aruco.DetectorParameters()
    param.minMarkerPerimeterRate=.009
    param.cornerRefinementMethod=cv.aruco.CORNER_REFINE_SUBPIX
    param.cornerRefinementWinSize=3
    detector=cv.aruco.ArucoDetector(cv.aruco.getPredefinedDictionary(cv.aruco.DICT_APRILTAG_36h11),param)
    found={}
    for scale in ([1,2] if w<=2200 else [1]):
        frame=im if scale==1 else cv.resize(im,None,fx=scale,fy=scale,interpolation=cv.INTER_CUBIC)
        corners,ids,_=detector.detectMarkers(frame)
        if ids is not None:
            for marker,c in zip(ids.ravel(),corners):
                if 1<=marker<=32 and int(marker) not in found:found[int(marker)]=c.reshape(4,2)/scale
        if len(found)>=4:break
    marks=[dict(id=k,box=(v/[w,h]).tolist()) for k,v in found.items()]
    try:
        fit=solve(kind,w,h,found)
        if not fit['hubs']:raise ValueError('No complete HUB opening projected. Mark the visible rims directly.')
        baseline=dict(marks=marks,fit=fit)
    except (ValueError,np.linalg.LinAlgError) as exc:
        baseline=dict(marks=marks,notice=str(exc))
    if not allow_model:return baseline
    # When the visible codes are clustered, projecting the opposite end
    # without any evidence there can put a HUB in the wrong place.
    fit=baseline.get('fit')
    uncertain=set()
    if fit:
        used=[found[k].mean(axis=0)[0]/w for k in fit['used']]
        for side,(x,y,a,b) in fit['hubs'].items():
            if not min(used)-.155<=x+a/2<=max(used)+.155:uncertain.add(side)
        if not uncertain:return baseline
    try:
        from landmarks import find_field
        estimate=find_field(encoded,kind,found)
        if estimate and estimate['hubs'] and (not fit or uncertain & estimate['hubs'].keys()):
            return dict(marks=marks,fit=estimate)
    except Exception as exc:
        print('Field model unavailable:',type(exc).__name__)
    if uncertain:
        for side in uncertain:
            for group in ('rims','hubs','throats'):fit[group].pop(side,None)
        if not fit['hubs']:
            return dict(marks=marks,notice='Detected tags are too far from the openings. Outline the visible HUBs.')
        fit['partial']=True
    return baseline


class Registration:
    """Estimate small camera movements relative to the calibration frame."""
    def __init__(self,frame):
        h,w=frame.shape[:2]
        self.size=(min(800,w),round(h*min(800,w)/w))
        self.scale=w/self.size[0]
        self.ref=self.gray(frame)
        self.pts=cv.goodFeaturesToTrack(self.ref,320,.012,10,blockSize=5)
        self.matrix=np.eye(2,3)
        self.w=w;self.h=h
        self.timeline=[]
        self.failed=0
    def gray(self,frame):
        return cv.cvtColor(cv.resize(frame,self.size),cv.COLOR_BGR2GRAY)
    def align(self,frame,t):
        ok=False
        if self.pts is not None and len(self.pts)>=15:
            new,status,errors=cv.calcOpticalFlowPyrLK(self.ref,self.gray(frame),self.pts,None,winSize=(17,17),maxLevel=3)
            valid=(status.ravel()>0)&(errors.ravel()<24)
            if valid.sum()>=12:
                src=self.pts[valid].reshape(-1,2)
                dst=new[valid].reshape(-1,2)
                M,keep=cv.estimateAffinePartial2D(src,dst,method=cv.RANSAC,ransacReprojThreshold=1.8)
                if M is not None and keep.sum()>=max(12,len(src)*.37):
                    if .8<np.linalg.norm(M[0,:2])<1.22 and abs(M[1,0])<.17:
                        M[:,2]*=self.scale
                        self.matrix=M
                        ok=True
        if not ok:self.failed+=1
        A=self.matrix
        self.timeline.append([round(t,4),round(A[0,0],7),round(A[1,0],7),round(A[0,2]/self.w,7),round(A[1,2]/self.h,7),int(ok)])
        return cv.warpAffine(frame,A,(self.w,self.h),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)

"""Optional camera calibration using Team Paradox's 2026 landmark network.

Indices follow the published 55-point model. The solve uses the selected
WPILib field dimensions. Decoded 36h11 codes take priority over learned
locations. Sparse or implausible projections must be checked manually.
"""
import cv2 as cv
import numpy as np
import field
from recognition import model


def infer(frame,net):
    h,w=frame.shape[:2]
    s=min(net.W/w,net.H/h)
    x,y=round(w*s),round(h*s)
    l=(net.W-x)//2;a=(net.H-y)//2
    im=np.full((net.H,net.W,3),114,np.uint8)
    im[a:a+y,l:l+x]=cv.resize(frame,(x,y))
    raw=cv.dnn.blobFromImage(im,1./255,swapRB=True)
    mu=np.array([.485,.456,.406],np.float32).reshape(1,3,1,1)
    std=np.array([.229,.224,.225],np.float32).reshape(1,3,1,1)
    pre=(raw-mu)/std
    out=net.run(pre)[0]
    out[:,:2]=(out[:,:2]*[net.W,net.H]-[l,a])/s
    return out



def coordinates(kind='welded'):
    tags,L,B,hubs=field.layout(kind)
    xyz=[tags[k].mean(axis=0) for k in range(1,33)]
    xyz.extend([(x,y,0.) for x in (0.,L,L*.5) for y in (0.,B)])
    xyz.append((.5*L,.5*B,0.))
    for side in ['blue','red']:
        arr=np.array([xyz[k-1] for k in field.HUB_TAGS[side]])
        xyz.extend([(x,y,z)for z in (0.,arr[:,2].mean()) for x in (arr[:,0].min(),arr[:,0].max()) for y in (arr[:,1].min(),arr[:,1].max())])
    return np.array(xyz,dtype=np.float64)


def solve_points(obj,img,w,h):
    # A range of angles of view. Keep the best consensus, then refine
    # camera geometry jointly with one common focal length.
    errscale=.009*w
    best=None
    for f in w*np.geomspace(.32,2.4,9):
        K=np.array([[f,0.,w*.5],[0.,f,h*.5],[0.,0.,1.]])
        try:
            ok,r,t,ids=cv.solvePnPRansac(obj,img,K,None,iterationsCount=100,reprojectionError=1.6*errscale,flags=cv.SOLVEPNP_EPNP)
            if not ok:continue
            R=cv.Rodrigues(r)[0]
            cam=-R.T@t
            if np.min((obj@R.T)[:,2]+t[2,0])<.25 or not .2<cam[2,0]<35:continue
            err=np.linalg.norm(cv.projectPoints(obj,r,t,K,None)[0].reshape(-1,2)-img,axis=1)
            score=np.sum(1/(1+(err/errscale)**2))
            if best is None or score>best[0]:best=score,K,r,t
        except cv.error:continue
    if not best:return None
    _,K,r,t=best
    for step in range(15):
        uv,J=cv.projectPoints(obj,r,t,K,None)
        e=img-uv.reshape(-1,2)
        dist=np.linalg.norm(e,axis=1)
        wt=np.repeat(1/np.sqrt(1+(dist/errscale)**2),2)
        J=np.column_stack((J[:,:6],(J[:,6]+J[:,7])*K[0,0]))
        upd=np.linalg.lstsq(J*wt[:,None],e.reshape(-1)*wt,rcond=None)[0]
        if np.linalg.norm(upd)<1.e-6:break
        factor=min(1.,.12/(abs(upd[6])+1.e-9))
        r+=upd[:3,None]*factor;t+=upd[3:6,None]*factor
        K[0,0]=K[1,1]=np.clip(K[0,0]*np.exp(upd[6]*factor),w*.28,w*4.)
    R=cv.Rodrigues(r)[0]
    cam=(-R.T@t).ravel()
    if not .3<cam[2]<35 or np.min((obj@R.T)[:,2]+t[2,0])<.25:return
    err=np.linalg.norm(cv.projectPoints(obj,r,t,K,None)[0].reshape(-1,2)-img,axis=1)
    return K@np.column_stack([R,t]),err,K[0,0]/w


def optimize(xyz,pixels,w,h,P,f):
    # Fit lens distortion only for wide views supported at both extremes.
    K=np.array([[w*f,0.,w*.5],[0.,w*f,h*.5],[0.,0.,1.]])
    z=np.linalg.solve(K,P)
    r=cv.Rodrigues(z[:,:3])[0]
    t=z[:,3:].copy()
    radial=np.zeros(5)
    scale=max(3.,.005*w)
    for _ in range(24):
        proj,jac=cv.projectPoints(xyz,r,t,K,radial)
        err=pixels-proj.reshape(-1,2)
        norms=np.linalg.norm(err,axis=1)
        weights=np.repeat((1+(norms/scale)**2)**-.5,2)
        J=np.column_stack([jac[:,:6],(jac[:,6]+jac[:,7])*K[0,0],jac[:,10]*.10])
        lhs=J*weights[:,None];rhs=err.reshape(-1)*weights
        reg=np.array([0]*6+[.00001,float(scale**2)*.4])
        change=np.linalg.solve(lhs.T@lhs+np.diag(reg),lhs.T@rhs-reg*np.array([0]*7+[radial[0]*10]))
        if np.linalg.norm(change)<1.e-6:break
        step=min(1.,.08/(abs(change[6])+1.e-9),.65/(abs(change[7])+1e-9))
        r+=change[:3,None]*step;t+=change[3:6,None]*step
        K[0,0]=K[1,1]=np.clip(K[0,0]*np.exp(change[6]*step),w*.28,w*3.)
        maxk=min(.65,float(.42*(K[0,0]/w)**2))
        radial[0]=np.clip(radial[0]+.1*change[7]*step,-maxk,maxk)
    def project(pts):return cv.projectPoints(np.array(pts,dtype=np.float64),r,t,K,radial)[0].reshape(-1,2)
    err=np.linalg.norm(project(xyz)-pixels,axis=1)
    return K@np.column_stack([cv.Rodrigues(r)[0],t]),err,float(K[0,0]/w),float(radial[0])


def fit_points(pred,w,h,kind,found):
    xyz=coordinates(kind)
    pred=np.asarray(pred,dtype=float).copy()
    good=(pred[:,2]>.67)&(pred[:,3]>.015)&np.isfinite(pred).all(axis=1)
    good&=(pred[:,0]>=0)&(pred[:,0]<w)&(pred[:,1]>=0)&(pred[:,1]<h)
    for marker,corners in found.items():
        pred[marker-1,:2]=np.mean(corners,axis=0)
        good[marker-1]=True
    ids=np.flatnonzero(good)
    if len(ids)<9:return
    img=pred[ids,:2]
    spread=np.ptp(img,axis=0)/[w,h]
    if spread[0]<.18 or spread[1]<.08:return
    obj=xyz[ids]
    q=solve_points(obj,img,w,h)
    if not q:return
    P,errors,f=q
    lens=None
    # Only add radial distortion if there are constraints on both sides of
    # the optical axis and the reduction in reprojection error is substantial.
    if len(ids)>=18 and min(img[:,0])<.25*w and max(img[:,0])>.75*w:
        Q,trial,fl,k=optimize(obj,img,w,h,P,f)
        # Grossly occluded landmarks have arbitrary positions. Demand
        # improvement at the median without sacrificing the central two thirds.
        if np.median(trial)<.88*np.median(errors) and np.quantile(trial,.65)<np.quantile(errors,.65)*1.12:
            P,errors,f,lens=Q,trial,fl,(fl,k)
    tolerance=max(3.,.013*w)
    accepted=errors<tolerance
    inliers=set(ids[accepted].tolist())
    if len(inliers)<max(8,len(ids)*.60):return
    rot=P[:,:3]
    pos=np.linalg.solve(rot,-P[:,3])
    if not .3<pos[2]<35 or not .30<f<3.5:return
    # A single partially visible HUB can mimic its mirror image. Require
    # several independent tag and base points in the same neighborhood.
    sides=set()
    for side,start in [('blue',39),('red',47)]:
        tags={i-1 for i in field.HUB_TAGS[side]}
        extra=set(range(start,start+8))
        group=extra|tags
        seen=group&inliers
        if len(seen)<5 or len(seen&tags)<1:continue
        if len((set(range(start+4,start+8))|tags)&seen)<3:continue
        if len(seen&set(range(start,start+4)))<1:continue
        if len(seen)<6 and not found:continue
        sides.add(side)
    if not sides:return
    used=[int(k) for k in found if k-1 in inliers]
    if found and not used:return
    local=next(iter(sides)) if len(sides)==1 else None
    rms=float(np.sqrt(np.mean(errors[accepted]**2)))
    fit=field.projection(kind,w,h,P,rms,used,local,'landmarks',lens,sides)
    fit['keypoints']=len(inliers)
    fit['anchors']=[[round(pred[i,0]/w,6),round(pred[i,1]/h,6)] for i in sorted(inliers)]
    return fit


def find_field(encoded,kind,found):
    frame=cv.imdecode(np.frombuffer(encoded,np.uint8),cv.IMREAD_COLOR)
    h,w=frame.shape[:2]
    if min(h,w)<120 or w<h or w>h*4:return
    preview=cv.resize(frame,(160,90),interpolation=cv.INTER_AREA)
    if np.std(preview)<19:return
    net=model('landmarks')
    if net is None:return
    predicted=infer(frame,net)
    return fit_points(predicted,w,h,kind,found)

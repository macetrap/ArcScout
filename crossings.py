"""Repair crossing flights without moving launches or reusing observations.

Each candidate must have an independently visible ascent. Follow the ascent
with a robust quadratic, then let nearby tracks compete for the later readings.
An alternative must improve fit and coverage to change a scoring decision.
"""
from bisect import bisect_left
from statistics import median
from math import hypot,sqrt
import numpy as np


def predict(f,t):
    return f[0]+t*(f[2]+t*f[4]),f[1]+t*(f[3]+t*f[5])


def error(f,p):
    x,y=predict(f,p[2])
    return hypot(x-p[3],y-p[4])


def fit_curve(points,initial):
    """Downweight outliers and favor uniform horizontal motion."""
    values=np.asarray(points)
    origin=values[0,2]
    t=values[:,2]-origin
    coords=values[:,3:5]
    design=np.column_stack((np.ones_like(t),t,t*t))
    weights=np.ones_like(t)
    for iteration in range(3):
        D=design.T*weights
        lhs=D@design
        rhs=D@coords
        lhs[2,2]+=.000015
        rhs[2,1]+=initial[5]*.000015
        coeff=np.linalg.solve(lhs,rhs)
        v=np.linalg.solve(lhs,[0.,0.,1.])
        coeff[:,0]-=v*coeff[2,0]*(.04/(1+v[2]*.04))
        if iteration<2:
            delta=design@coeff-coords
            weights=1/(1+np.sum(delta*delta,axis=1)/(.085 if iteration==0 else .011))
    c,d,e=coeff
    return tuple(np.concatenate((c-origin*(d-origin*e),d-2*origin*e,e)).tolist())


def merit(fit,points):
    return sum(1/(1+(error(fit,p)/.20)**2)-.15 for p in points)


def initial_segment(arc):
    if arc.rank<.60:return
    points=[p for p in arc.points if p[2]-arc.points[0][2]<=.41]
    if len(points)<8 or points[-1][2]-points[0][2]<.27:return
    prior=fit_curve(points,arc.fit)
    x,y,vx,vy,ax,ay=prior
    if not 10<ay<93 or not -100<vy<-10:return
    hx,hy,w,h=arc.seed.hub
    disc=vy*vy-4*ay*(y-hy)
    if disc<=0:return
    arrival=(-vy+sqrt(disc))/(2*ay)
    if not .56<arrival<1.70:return
    errs=[error(prior,p) for p in points]
    if median(errs)>.145 or sum(k<.25 for k in errs)<.76*len(points):return
    if abs(predict(prior,arrival)[0]-hx)>.90*w:return
    return points,prior,arrival

def rebuild(search,arc,points,prior,arrival):
    t0=search.clock[arc.seed.frame]
    fit=prior
    begin=points[-1][0]+1
    end=t0+arrival+.24
    # Gather candidate locations even at crossings. Only unclaimed
    # measurements can enter the actual path.
    for horizon in (.66,.89,arrival+.24):
        if t0+horizon>end+.02:continue
        last=bisect_left(search.clock,t0+horizon)
        if last<=begin:continue
        extra=search.sample(arc.seed,fit,begin,last,.82,True,support=True)
        if len(extra)>=3:
            refined=fit_curve(points+extra,fit)
            a,b=predict(prior,arrival)
            c,d=predict(refined,arrival)
            if hypot(a-c,b-d)<2.1:fit=refined
    if not 9<fit[5]<93:return
    seq=search.sample(arc.seed,fit,begin,bisect_left(search.clock,end),.70,True,support=True)
    return fit,seq


def compare(search,arc,event,head,fit,seq):
    hx,hy,w,h=arc.seed.hub
    points=head[:]
    peak=-.5*fit[3]/fit[5]
    throat=search.throats.get(search.sides[event['team']],(0.,0.))[1]
    for p in seq:
        gap=p[2]-points[-1][2]
        under=points[-1][2]>peak+.12 and points[-1][4]>=hy-1.6
        if gap>(max(2.1*search.step,.055) if under else .44):break
        if p[4]>hy+1.1 and gap>max(.092,2.1*search.step):break
        points.append(p)
        if p[2]>peak and p[4]>max(hy,throat)+1.45:break
    late=[p for p in points if p[2]>peak+.10]
    if len(late)<3 or late[-1][2]-late[0][2]<.065:return
    if median(error(fit,p) for p in late)>.19:return

    alt=type(arc)(arc.seed,arc.rank,fit,points)
    result=search.resolve(alt,allow_deflection=False)
    if not result or result['result']=='unknown':return
    gain=merit(fit,points)-merit(arc.fit,arc.points)
    if result['result']!=event['result']:
        if gain<1.3:return
        result['review']=True
        result['reason']='Rechecked crossing · '+result['reason']
    else:
        if gain<-.085*len(arc.points):return
        result['review']=event['review'] or result['review']
        if 'Close robots' in event['reason']:result['reason']=event['reason']
    result['team']=event['team']
    return alt,result

def reconcile_window(search,order,stop):
    # Keep each near-robot rising segment and each unresolved low-quality
    # trajectory reserved while seeking a better assignment after a crossing.
    fixed=search.taken
    heads={}
    for j,i in enumerate(order):
        if j%50==0 and stop():raise InterruptedError()
        a=search.arcs[i]
        verified=initial_segment(a)
        if verified:
            heads[i]=verified
            fixed.difference_update(p[:2] for p in a.points[len(verified[0]):])
    drafts={}
    for j,(i,info) in enumerate(heads.items()):
        if j%40==0 and stop():raise InterruptedError()
        draft=rebuild(search,search.arcs[i],*info)
        if draft:drafts[i]=draft
        else:fixed.update(p[:2] for p in search.arcs[i].points)
    for attempt in range(8):
        # Competing measurements belong to the closest supported trajectory.
        # A rejected change locks in all of its original points on the next round.
        wins={}
        for i,(fit,seq) in drafts.items():
            for p in seq:
                k=p[:2]
                if k in fixed:continue
                cost=error(fit,p)
                if k not in wins or wins[k][0]>cost:wins[k]=cost,i
        changes={}
        for i,(fit,seq) in drafts.items():
            free=[p for p in seq if p[:2] not in fixed and wins[p[:2]][1]==i]
            proposal=compare(search,search.arcs[i],search.events[i],heads[i][0],fit,free)
            if proposal:changes[i]=proposal
        lost=drafts.keys()-changes.keys()
        if not lost:
            for i,pair in changes.items():search.arcs[i],search.events[i]=pair
            break
        for i in lost:
            drafts.pop(i)
            fixed.update(p[:2] for p in search.arcs[i].points)
        if stop():raise InterruptedError()
    for i in heads:fixed.update(p[:2] for p in search.arcs[i].points)


def reassociate(search,stop,progress):
    # Bound the scratch memory even for long matches. All paths outside the
    # current window stay reserved. At a boundary this favors the original fit.
    order=sorted(range(len(search.events)),key=lambda i:search.events[i]['time'])
    start=0
    while start<len(order):
        end=start+1
        limit=search.events[order[start]]['time']+4.
        while end<min(len(order),start+192) and search.events[order[end]]['time']<limit:
            end+=1
        window=order[start:end]
        if any(search.events[i]['result']!='made' for i in window):
            reconcile_window(search,window,stop)
        start=end
        progress(end/len(order))

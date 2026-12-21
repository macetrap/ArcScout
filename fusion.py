"""Fuse independent camera observations while retaining simultaneous launches."""
from bisect import bisect_left,bisect_right
import math


def distance(a,b):
    delta=abs(a['time']-b['time'])
    if delta>.140001:return math.inf
    return .55*delta+.45*min(.13,abs(a['end']-b['end']))


def lane(a,b):
    # Compare two same-team releases relative to the direction of travel.
    # Mirrored side views can reverse the left/right order of the launchers.
    p,q=a.get('path'),b.get('path')
    if not p or not q:return 0
    dx=p[0][1]-q[0][1]
    u=p[-1][1]-p[0][1]
    v=q[-1][1]-q[0][1]
    if u*v<=0 or min(abs(u),abs(v))<.036 or abs(dx)<.008:return 0
    return 1 if dx*u>0 else -1


def align(left,right):
    """Maximum saving over skipping every observation, using a sparse prefix tree.

    Only neighboring timestamps can pair. One view contributes at most one
    observation to each group. All proposals for an event are evaluated
    before updating the tree so one event cannot be matched twice.
    """
    times=[e['time'] for e in right]
    tree=[(0.,None)]*(len(right)+1)
    def prior(k):
        best=(0.,None)
        while k:
            if tree[k][0]>best[0]:best=tree[k]
            k-=k&-k
        return best
    for i,a in enumerate(left):
        t=a['time']
        updates=[]
        for j in range(bisect_left(times,t-.140001),bisect_right(times,t+.140001)):
            benefit,node=prior(j)
            updates.append((j+1,(benefit+.17-distance(a,right[j]),(i,j,node))))
        for k,value in updates:
            while k<len(tree):
                if value[0]>tree[k][0]:tree[k]=value
                k+=k&-k
    node=prior(len(right))[1]
    pairs=[]
    while node is not None:
        i,j,node=node
        pairs.append([i,j])
    pairs.reverse()
    # Only exchange neighbours within a single 30 fps frame. Never compare
    # predicted outcomes when pairing, so a genuine disagreement stays visible.
    for a,b in zip(pairs,pairs[1:]):
        p,q=left[a[0]],left[b[0]]
        r,s=right[a[1]],right[b[1]]
        if q['time']-p['time']>.034 or abs(s['time']-r['time'])>.034:continue
        order=lane(p,q)*lane(r,s)
        keep=distance(p,r)+distance(q,s)
        swap=distance(p,s)+distance(q,r)
        if swap+.052*order+.002<keep:
            a[1],b[1]=b[1],a[1]
    return pairs


def fuse(views):
    groups=[]
    for i,view in enumerate(views):
        pending=view['events']
        used=set()
        for team in {e['team'] for e in pending}:
            left=sorted((k for k,g in enumerate(groups) if g[0]['team']==team),key=lambda k:groups[k][0]['time'])
            right=sorted((j for j,e in enumerate(pending) if e['team']==team),key=lambda j:pending[j]['time'])
            if not left or not right:continue
            pairs=align([groups[k][0] for k in left],[pending[j] for j in right])
            for u,v in pairs:
                k,j=left[u],right[v]
                groups[k].append(dict(pending[j],camera=i,flight=j))
                used.add(j)
        for j,e in enumerate(pending):
            if j not in used: groups.append([dict(e,camera=i,flight=j)])
    out=[]
    for group in groups:
        best=max(group,key=lambda e:(e['result']!='unknown',not e['review'],len(e['path'])))
        known=[e['result'] for e in group if e['result']!='unknown']
        rec={k:v for k,v in best.items() if k not in ('path','flight')}
        if len(set(known))>1:
            rec.update(result='unknown',reason='Views disagree',review=True)
        elif len(known)>1 and all('Close robots' not in e['reason'] for e in group):
            rec.update(review=False,reason='Views agree')
        elif len(group)==1 and sum(best['team'] in v['tracks'] for v in views)>1:
            rec.update(review=True,reason='One view only · '+best['reason'])
        rec['views']=[e['camera'] for e in group]
        rec['flights']=[[e['camera'],e['flight']] for e in group]
        out.append(rec)
    out.sort(key=lambda e:e['time'])
    for i,rec in enumerate(out):rec['prediction']=i
    return out

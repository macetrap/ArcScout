"""Re-run the bundled synthetic regression or check exported tracks against independent labels."""
import json, math, csv, argparse, re
from bisect import bisect_left
from collections import defaultdict

def read_events(file):
    events=[]
    for i,row in enumerate(csv.DictReader(file),2):
        team=row['team'].strip()
        t=float(row['time'])
        result=row['result'].strip().lower()
        if not (re.fullmatch('[0-9]{1,5}',team) and math.isfinite(t) and t>=0 and result in ('made','miss','unknown')):
            raise ValueError(f'Check CSV line {i}. Expected team, time in seconds and made, miss or unknown.')
        events.append(dict(team=team,time=t,result=result))
    return events

def event_score(pred,ref,tolerance=.034):
    """Maximum number of one-to-one matches by team within a fixed time tolerance."""
    if not 0<=tolerance<=1:raise ValueError('Use a tolerance between 0 and 1 second.')
    hits=0
    for team in {r['team'] for r in ref}:
        times=lambda rows:sorted(r['time'] for r in rows if r['team']==team)
        x,y=times(pred),times(ref)
        a=b=0
        while a<len(x) and b<len(y):
            if abs(x[a]-y[b])<=tolerance+.000001:
                hits+=1;a+=1;b+=1
            elif x[a]<y[b]:a+=1
            else:b+=1
    n=len(pred)+len(ref)
    return hits,len(pred)-hits,len(ref)-hits,(2*hits/n if n else None)

def score_events(pred,ref,tolerance=.034):
    if not ref:raise ValueError('Label each attempt in the reference file.')
    result={}
    for name in ['Attempts','Made']:
        if name=='Made' and any(e['result']=='unknown' for e in ref):
            print('Made F1 unavailable. Some reference outcomes are unknown.')
            continue
        subset=lambda rows:[e for e in rows if name=='Attempts' or e['result']=='made']
        tp,fp,fn,score=event_score(subset(pred),subset(ref),tolerance)
        value='N/A' if score is None else f'{score:.1%}'
        print(f'{name} F1 {value} ({tp} matched, {fp} extra, {fn} missed)')
        result[name]=score
    return result

def score_tracks(rows, labels):
    samples=defaultdict(list)
    for row in rows:
        samples[int(row['view']),row['team']].append(tuple(float(row[k]) for k in ('time','x','y','w','h','quality')))
    for series in samples.values(): series.sort()
    total=ok=0
    for ref in labels:
        total+=1
        key=int(ref['view']),ref['team']
        pts=samples.get(key,[])
        t,x,y,w,h=(float(ref[k]) for k in ('time','x','y','w','h'))
        if not pts: continue
        j=bisect_left(pts,(t,))
        u,a,b,c,d,q=min(pts[max(0,j-1):j+1],key=lambda p:abs(p[0]-t))
        intersection=max(0,min(x+w/2,a+c/2)-max(x-w/2,a-c/2))*max(0,min(y+h/2,b+d/2)-max(y-h/2,b-d/2))
        iou=intersection/max(w*h+c*d-intersection,1e-10)
        ok+=int(abs(u-t)<=.06 and q>0 and iou>=.5)
    if not total:raise ValueError('No reference positions supplied.')
    print(f'Team and bumper location correct at {ok}/{total} labeled positions ({ok/total:.1%}).')
    return ok/total

def labels(case='practice'):
    for camera in (0,1):
        for k,team in enumerate(['3141','5926','5358']):
            for frame in range(0,315,5):
                t=frame/30
                x=[172+58*math.sin(t*.72),377+72*math.sin(t*.57),1080-56*math.sin(t*.79)][k]
                y=[527+24*math.cos(t*.8),640-16*math.sin(t*.81),563+31*math.sin(t*.95)][k]
                if camera:x,y=1280-x*.91-35,y*.82+49-.04*x
                a,b,w,h=round(x)/1280,round(y)/720,108/1280,22/720
                if case=='distant':
                    # The near and far portions were scaled independently.
                    ox,oy,sx,sy=(1132,346,352,198) if camera else (
                        (610,340,232,130) if k<2 else (310,160,1280,720))
                    a,b,w,h=(ox+sx*a)/1920,(oy+sy*b)/1080,sx*w/1920,sy*h/1080
                yield dict(view=camera+1,team=team,time=t,x=a,y=b,w=w,h=h)

def score_gaps(actual,ref):
    if len(actual)!=len(ref):raise SystemExit('Unexpected number of tracking gaps.')
    for p,q in zip(actual,ref):
        if (p['team']!=q['team'] or p['regained']!=q['regained'] or
            max(abs(p[k]-q[k]) for k in ('start','end'))>.018):
            raise SystemExit('Tracking gap disagrees with the known occlusion.')
    print('Synthetic tracking gaps passed. Correct team, timing to one frame, and recovery status for all',len(ref),'intervals.')

def run(mode,case):
    from app import ROOT, analyze, fuse, FuelNet
    demo=json.loads((ROOT/(case+'.json')).read_text())
    net=FuelNet()
    views=[analyze(ROOT/f'{case}{i}.mp4',cfg,mode,net) for i,cfg in enumerate(demo['views'])]
    if case=='gaps':
        score_gaps(views[0]['losses'],demo['losses'])
        return
    events=fuse(views)
    print(f'Synthetic demo only. {len(events)} attempts, {sum(e["result"]=="made" for e in events)} made. Analysis time {sum(v["seconds"] for v in views):.2f} s for both views.')
    rows=(dict(view=i+1,team=team,time=t,x=x,y=y,w=w,h=h,quality=q) for i,v in enumerate(views)
          for team,tr in v['tracks'].items() for t,x,y,w,h,q in tr)
    duration=min(v['duration'] for v in views)
    rate=score_tracks(rows,(a for a in labels(case) if a['time']<duration))
    if case=='distant':
        for i,v in enumerate(views):
            for team in sorted(set(e['team'] for e in demo['truth'])):
                print('View',i+1,'team',team)
                scores=score_events([e for e in v['events'] if e['team']==team],
                                    [e for e in demo['truth'] if e['team']==team])
                if any(f is None or f<.80 for f in scores.values()):
                    raise SystemExit('One distant or close shooter fell below 80%.')
    scores=score_events(events,demo['truth'])
    if rate<.8 or len(scores)!=2 or any(v is None or v<.8 for v in scores.values()):
        raise SystemExit('One or more synthetic checks fell below 80%.')
    print('Synthetic regression passed. This does not establish real-match accuracy.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=['balanced','fast','detail','rapid'],default='rapid')
    group=p.add_mutually_exclusive_group()
    group.add_argument('--tracks',nargs=2,metavar=('PREDICTIONS','REFERENCE'))
    group.add_argument('--shots',nargs=2,metavar=('PREDICTIONS','REFERENCE'))
    p.add_argument('--tolerance',type=float,default=.034,help='Shot matching tolerance in seconds')
    p.add_argument('--case',choices=['practice','rapid','dense','twin','distant','gaps'],default='rapid')
    args=p.parse_args()
    if args.tracks or args.shots:
        pred,ref=args.tracks or args.shots
        with open(pred,encoding='utf-8-sig') as a,open(ref,encoding='utf-8-sig') as b:
            if args.tracks:score_tracks(csv.DictReader(a),csv.DictReader(b))
            else:score_events(read_events(a),read_events(b),args.tolerance)
    else:run(args.mode,args.case)

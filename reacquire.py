"""Recover a missing team without handing its number to the nearest ally."""
from math import hypot

import cv2 as cv
import numpy as np

from recognition import model,read_bumper


def lettering(strip):
    """A fixed-size view of white lettering, or None on a blank strip."""
    if strip.shape[0]<7 or strip.shape[1]<26:return None
    b,g,r=cv.split(strip)
    plane=cv.min(b,cv.min(g,r))
    white=cv.inRange(plane,125,255)
    if not .027< cv.countNonZero(white)/white.size <.32:return None
    patch=cv.resize(plane,(72,16),interpolation=cv.INTER_AREA)
    if cv.meanStdDev(patch)[1][0,0]<22:return None
    return patch


def similarity(template,pixels):
    if template is None or pixels is None:return None
    padded=cv.copyMakeBorder(pixels,2,2,6,6,cv.BORDER_REPLICATE)
    return cv.minMaxLoc(cv.matchTemplate(padded,template,cv.TM_CCOEFF_NORMED))[1]


def strip_at(frame,box):
    x,y,w,h=box
    return frame[max(0,round(y-h/2)):round(y+h/2),max(0,round(x-w/2)):round(x+w/2)]


def compatible(r,frame,det):
    # A robot that reappears in place can be confirmed immediately as
    # before. If both strips carry clearly visible but different lettering,
    # leave the identity open for the wider search below.
    if r.lost<.18 or r.letters is None:return True
    letters=lettering(strip_at(frame,det))
    value=similarity(r.letters,letters)
    return value is None or value>.80


class Rediscovery:
    """An occasional search after a sustained gap. Keep the underlying gap.

    Use only observed strips, require matching evidence on two separate
    frames, and decline contested candidates. No extrapolated locations are
    backfilled into the flight evidence or into the exported track.
    """
    def __init__(self):
        self.next=0.
        self.prior={}
        self.reader=None
        self.load=True

    def identify(self,frame,box,side):
        try:
            if self.load:
                self.load=False
                self.reader=model('digits')
            if self.reader:
                word=read_bumper(self.reader,frame,box,side,{})
                if word and word[1]>=.977:return word[0]
        except Exception:
            # Number reading is optional. Never lose the rest of the video.
            self.reader=None

    def inspect(self,frame,hsv,robots,t,dt,mask_for):
        targets=[r for r in robots if not r.pending and r.lost>=.18 and r.base>=26]
        if not targets:
            self.prior.clear()
            return
        if t<self.next:return
        self.next=t+(.11 if min(r.lost for r in targets)<2. else .25)
        H,W=frame.shape[:2]
        eligible={}
        for side in {r.side for r in targets}:
            missing=[r for r in targets if r.side==side]
            visible=[r for r in robots if r.side==side and not r.pending and r not in targets]
            smallest=min(r.base for r in missing)
            mask=mask_for(hsv,side)
            mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,max(3,round(.09*smallest))),np.uint8))
            proposals=[]
            for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
                l,u,w,h=cv.boundingRect(c)
                if not (.58*smallest<w and h>=7 and 1.95*h<w<8.6*h and .18*H<u):continue
                x,y=l+w/2,u+h/2
                if any(hypot(x-r.x,y-r.y)<.58*max(w,r.w) for r in visible):continue
                if cv.contourArea(c)<.39*w*h:continue
                cand=(x,y,w,h)
                owners=[r for r in missing if .58*r.base<w<1.82*r.base and
                        hypot(x-r.x,y-r.y)<r.base*(1.+r.lost*7.)]
                if not owners:continue
                pixels=lettering(frame[u:u+h,l:l+w])
                if pixels is None:continue
                grades=sorted([(similarity(r.letters,pixels) or 0.,r) for r in owners],
                              key=lambda p:-p[0])
                proposals.append((grades[0][0],cand,grades))
            # Even during a long occlusion, never run a number model on
            # every region of a scoreboard or every spectator in the crowd.
            for strength,box,grades in sorted(proposals,key=lambda p:-p[0])[:3]:
                word=self.identify(frame,box,side)
                if word:
                    matches=[r for _,r in grades if r.team==word]
                    if not matches:continue
                    owner=matches[0]
                    evidence='number'
                else:
                    if strength<.847 or (len(grades)>1 and strength-grades[1][0]<.08):continue
                    owner=grades[0][1]
                    diff=cv.norm(owner.patch(frame,*box),owner.template,cv.NORM_L1)/(36*20*3)
                    if diff>32:continue
                    evidence='appearance'
                eligible.setdefault(owner.team,[]).append((box,evidence))
        past=self.prior
        self.prior={}
        for r in targets:
            offered=eligible.get(r.team,[])
            if len(offered)!=1:continue
            box,how=offered[0]
            self.prior[r.team]=(t,box,how)
            if r.team not in past:continue
            when,old,previous=past[r.team]
            if when<t-r.lost-.001 or t-when>.36:continue
            if how!=previous or not .69<old[2]/box[2]<1.45:continue
            if hypot(box[0]-old[0],box[1]-old[1])>box[2]*(.32+6.*(t-when)):continue
            r.rejoin(frame,box,t,dt,how)


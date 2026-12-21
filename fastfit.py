"""Bounded batches for the optional compiled early flight search."""
from array import array
from bisect import bisect_left
from ctypes import CDLL, c_double, c_void_p, c_int
import os
from pathlib import Path
import sys


def load_matcher():
    if sys.platform!='win32' or os.getenv('ARCSCOUT_PORTABLE')=='1':return None
    try:
        func=CDLL(str(Path(__file__).resolve().parent/'native'/'flight_match.dll')).search_v1
        func.argtypes=[c_void_p]*3+[c_int]*5+[c_void_p,c_int]+[c_double]*5+[c_void_p]
        func.restype=c_int
        return func
    except (AttributeError,OSError):
        return None


match=load_matcher()


class Batch:
    """Freeze only the current proposal interval and its look-ahead.
    Assignments cannot change until all proposals in the batch are scored.
    """
    def __init__(self,search,start,count):
        self.first=start
        stop=bisect_left(search.clock,search.clock[min(search.n,start+count)-1]+.49)
        self.clock=array('d',search.clock[start:stop])
        self.offsets=array('i',[0])
        self.xy=array('d')
        self.answer=(c_double*6)()
        self.deadline=max(.125,search.step*4)
        for i in range(start,stop):
            for j,pt in enumerate(search.frames[i]):
                if j>=search.moving[i]:break
                self.xy.extend(pt)
                if (i,j) in search.taken:self.xy[-1]=-1.
            self.offsets.append(len(self.xy)//4)
        self.args=(self.clock.buffer_info()[0],self.offsets.buffer_info()[0],
                   self.xy.buffer_info()[0],len(self.clock),len(self.xy)//4)

    def candidates(self,seed,intervals,end):
        pairs=array('i',(k-self.first for pair in intervals for k in pair))
        status=match(*self.args,seed.frame-self.first,end-self.first,seed.idx,
                     pairs.buffer_info()[0],len(intervals),*seed.hub[:3],
                     seed.cost,self.deadline,self.answer)
        if status<0:return None
        return [tuple(self.answer)] if status else []

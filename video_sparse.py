"""Sparse seek-based video comparisons. No audio or byte-identity claim."""
import os,math,json,hashlib
from pathlib import Path
from collections import OrderedDict,Counter
import cv2
import numpy as np
from engine import check,signature,close,unchanged

class VideoSamples:
    def __init__(self,cache,stop):
        self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True)
        self.stop=stop;self.records=OrderedDict();self.dirty=set();self.cap=None;self.open_key=None
    def key(self,e):
        return os.path.normcase(os.path.abspath(e['path']))
    def file(self,key):
        return self.cache/('sparse-'+hashlib.sha256(os.fsencode(key)).hexdigest()+'.json')
    def record(self,e):
        key=self.key(e)
        if key in self.records:
            self.records.move_to_end(key);return self.records[key]
        meta=[key,e['size'],e['mtime']]
        try:
            r=json.loads(self.file(key).read_text(encoding='utf-8'))
            if r['version']!=1 or r['meta']!=meta:raise ValueError()
        except (OSError,ValueError,TypeError,KeyError):
            r=dict(version=1,meta=meta,info=None,samples={})
        self.records[key]=r
        while len(self.records)>32:
            old=next(iter(self.records));self.flush(old);self.records.pop(old)
        return r
    def open(self,e):
        check(self.stop)
        key=self.key(e)
        if self.open_key!=key:
            self.release()
            if not unchanged(e):raise OSError('Datei verändert oder nicht verfügbar')
            self.cap=cv2.VideoCapture(e['path'])
            if not self.cap.isOpened():
                self.release();raise OSError('Video nicht lesbar')
            self.open_key=key
        return self.cap
    def info(self,e):
        r=self.record(e)
        if r['info'] is None:
            c=self.open(e);fps=c.get(cv2.CAP_PROP_FPS);n=c.get(cv2.CAP_PROP_FRAME_COUNT)
            if not math.isfinite(fps) or not math.isfinite(n) or fps<=0 or n<=0:raise ValueError('Keine gültige Laufzeit')
            r['info']=[int(c.get(cv2.CAP_PROP_FRAME_WIDTH)),int(c.get(cv2.CAP_PROP_FRAME_HEIGHT)),n/fps,fps,n]
            self.dirty.add(self.key(e))
        w,h,d,_,_=r['info'];e.update(w=w,h=h,duration=d)
        return r['info']
    def frames(self,e,times):
        r=self.record(e);_,_,d,fps,n=self.info(e)
        ids=[min(int(n)-1,max(0,int(t*fps+.5))) for t in times]
        for frame in sorted(set(ids)):
            check(self.stop)
            k=str(frame)
            if k in r['samples']:continue
            c=self.open(e)
            c.set(cv2.CAP_PROP_POS_FRAMES,frame)
            ok,fr=c.read()
            if ok:r['samples'][k]=signature(cv2.cvtColor(fr,cv2.COLOR_BGR2RGB))
            else:r['samples'][k]=None
            self.dirty.add(self.key(e))
        return [r['samples'][str(i)] for i in ids]
    def flush(self,key):
        if key not in self.dirty:return
        r=self.records[key];p=self.file(key);tmp=p.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(r,separators=(',',':')),encoding='utf-8');tmp.replace(p)
            self.dirty.discard(key)
        except OSError:pass
    def release(self):
        if self.cap is not None:self.cap.release()
        self.cap=None;self.open_key=None
    def checkpoint(self):
        self.release()
        for key in list(self.dirty):self.flush(key)

def enough(a,b,threshold=.9):
    good=[x for x,y in zip(a,b) if x is not None and y is not None and close(x,y,10)]
    if not a or len(good)/len(a)<threshold:return None
    unique=[]
    for f in good:
        if all(not close(f,x,5) for x in unique):unique.append(f)
        if len(unique)>=4:return len(good)/len(a)
    return None

def times_for(d,step,minimum=6):
    n=max(minimum,math.ceil(d/step))
    return [(i+.5)*d/n for i in range(n)]

def full_match(a,b,reader):
    da=reader.info(a)[2];db=reader.info(b)[2]
    if abs(da-db)>max(1.0,min(5,.005*max(da,db))):return None
    n=min(30,max(8,math.ceil(min(da,db)/30)))
    f=[(i+.5)/n for i in range(n)]
    x=reader.frames(a,[v*da for v in f]);y=reader.frames(b,[v*db for v in f])
    r=enough(x,y)
    if r is None:return None
    # Extra, independently placed samples only for plausible matches.
    f=[(i+.25)/n for i in range(n)]
    r2=enough(reader.frames(a,[v*da for v in f]),reader.frames(b,[v*db for v in f]))
    return (0,0,(r+r2)/2,min(da,db)) if r2 is not None else None

def trim_match(a,b,reader,strict=False,hint=None):
    da=reader.info(a)[2];db=reader.info(b)[2]
    if da>db:
        r=trim_match(b,a,reader,strict,None if hint is None else -hint)
        return None if r is None else (r[1],r[0],r[2],r[3])
    diff=db-da
    # Stage 3 only: substantial retained portion. Short excerpts are stage 4.
    if da<4 or diff<=1 or da/db<.5:return None
    fast=times_for(da,60)
    test=sorted(set(fast+times_for(da,15))) if strict else fast
    aa=reader.frames(a,test)
    def verify(delta):
        if delta<-.5 or delta>diff+.5:return None
        delta=max(0,min(diff,delta))
        r=enough(aa,reader.frames(b,[t+delta for t in test]),.9 if strict else .85)
        return (0,delta,r,da) if r is not None else None
    if hint is not None:
        r=verify(hint)
        if r:return r
    # Try common edits (only tail, only start, equal cuts) first.
    for delta in dict.fromkeys((0,diff,diff/2)):
        check(reader.stop)
        r=verify(delta)
        if r:return r
    # Offset discovery: long video at fixed grid, short video near two anchors.
    # This permits arbitrary offsets without decoding each intervening frame.
    grid_step=3 if strict else 5
    votes=Counter()
    for fraction in (.35,.65):
        anchor=da*fraction
        ats=[max(.1,min(da-.1,anchor+k*.5)) for k in range(-grid_step,grid_step+1)]
        ats=sorted(set(ats))
        sigs=reader.frames(a,ats)
        lo=max(0,anchor-grid_step/2)
        hi=min(db-.1,anchor+diff+grid_step/2)
        ts=[float(i*grid_step) for i in range(math.ceil(lo/grid_step),math.floor(hi/grid_step)+1)]
        bs=reader.frames(b,ts)
        for t,s in zip(ats,sigs):
            if s is None:continue
            for u,z in zip(ts,bs):
                if z is not None and close(s,z,10):
                    delta=u-t
                    if -.5<=delta<=diff+.5:votes[round(delta*2)/2]+=1
    for delta,_ in votes.most_common(24):
        check(reader.stop)
        for off in (0,-.25,.25,-.5,.5):
            r=verify(delta+off)
            if r:return r
    return None

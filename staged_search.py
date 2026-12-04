"""Resumable stage search. The worker owns its data until it returns.
Completed pair/group units are recorded; a stopped unit is retried.
"""
import os,json,hashlib,copy,time,threading
from pathlib import Path
from collections import defaultdict,OrderedDict
from engine import check,Cancelled,digest,unchanged,photo,video,video_match,close
from video_fast import visual_scan,PreparedVideo,sample_video
from engine import signature
import cv2
from video_sparse import VideoSamples,full_match,trim_match

STAGES=('1','2','3a','3b','4')
LABELS={'1':'Exakte Kopien','photo':'Fotos – Inhalt','2':'Gleiche vollständige Videos','3a':'Gekürzte Videos – schnell','3b':'Gekürzte Videos – streng','4':'Beliebige Videoausschnitte'}
KINDS={'2':'Video-Stichprobe 2','3a':'Video-Kürzung 3a','3b':'Video-Kürzung 3b','4':'Video-Teilinhalte'}
ALL_KINDS=set(KINDS.values())|{'Exakt','Identischer Bildinhalt','Ähnliches Foto','Ähnliches Video'}

def init_data(entries,errors,roots,options,visual):
    return dict(entries=entries,pairs=[],errors=errors,search=dict(version=1,roots=list(roots),options=list(options),visual=bool(visual),done=[],cursor={},hashes={},photo_exact=False))

def prepare(data,roots,options,visual):
    if 'search' not in data:
        data['search']=dict(version=1,roots=list(roots),done=[],cursor={},hashes={},photo_exact=False)
    s=data['search'];s.update(options=list(options),visual=bool(visual))
    return s

def run_stages(data,stop,progress,checkpoint,cache_path,options,visual):
    """Return 'paused' or 'done'; checkpoint copies are delivered by caller."""
    s=prepare(data,[],options,visual);entries=data['entries'];cache=Path(cache_path)
    cache.mkdir(parents=True,exist_ok=True)
    bypair={}
    rank={'Exakt':100,'Identischer Bildinhalt':90,'Video-Teilinhalte':40,'Ähnliches Video':40,'Video-Kürzung 3b':30,'Video-Kürzung 3a':20,'Video-Stichprobe 2':10,'Ähnliches Foto':10}
    for p in data['pairs']:bypair[(p['a'],p['b'])]=p
    def put(a,b,kind,score,x=0,y=0,span=0):
        if a>b:a,b,x,y=b,a,y,x
        old=bypair.get((a,b))
        if old is not None and rank.get(old['kind'],0)>=rank.get(kind,0):return
        bypair[(a,b)]=dict(a=a,b=b,kind=kind,score=score,offset_a=x,offset_b=y,span=span)
    def sync():
        data['pairs']=list(bypair.values())
    def error(i,exc):
        msg=f'{entries[i]["path"]}: {exc}'
        if msg not in data['errors']:data['errors'].append(msg)
    last=time.monotonic()
    def tick(force=False):
        nonlocal last
        if force or time.monotonic()-last>=15:
            reader.checkpoint();sync();checkpoint(data,force);last=time.monotonic()
    reader=VideoSamples(cache,stop)
    dense=OrderedDict()
    def dense_for(i):
        if i in dense:dense.move_to_end(i);return dense[i]
        e=entries[i];key=os.path.normcase(os.path.abspath(e['path']))
        dest=cache/(hashlib.sha256(os.fsencode(key)).hexdigest()+'.json')
        meta=[key,e['size'],e['mtime'],e['kind']]
        try:
            saved=json.loads(dest.read_text(encoding='utf-8'))
            if saved['version']!=1 or saved['meta'][:4]!=meta:raise ValueError()
            sig,w,h,dur=saved['payload'];p=PreparedVideo(sig)
        except (OSError,ValueError,TypeError,KeyError,OverflowError):
            partial=dest.with_name('partial-'+dest.name)
            try:
                saved=json.loads(partial.read_text(encoding='utf-8'))
                resume=saved['sig'] if saved['meta']==meta and saved['version']==1 else []
            except (OSError,ValueError,TypeError,KeyError):resume=[]
            def save_partial(seq):
                try:
                    tmp=partial.with_suffix('.tmp');tmp.write_text(json.dumps(dict(version=1,meta=meta,sig=seq),separators=(',',':')),encoding='utf-8');tmp.replace(partial)
                except OSError:pass
            sig,w,h,dur=sample_video(e['path'],stop,signature,check,resume,save_partial)
            if not unchanged(e):raise OSError('Datei während der Analyse verändert')
            p=PreparedVideo(sig)
            try:
                tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(dict(version=1,meta=meta+[s['hashes'].get(str(i))],payload=[sig,w,h,dur]),separators=(',',':')),encoding='utf-8');tmp.replace(dest)
            except OSError:pass
            else:
                try:partial.unlink(missing_ok=True)
                except OSError:pass
        e.update(w=w,h=h,duration=dur)
        dense[i]=p
        while len(dense)>8:dense.popitem(last=False)
        return p
    def exact_stage(kind,stage):
        groups=defaultdict(list)
        for i,e in enumerate(entries):
            if e['kind']==kind:groups[e['size']].append(i)
        groups=list(groups.values())
        start=s['cursor'].get(stage,0)
        for k in range(start,len(groups)):
            check(stop);ids=[i for i in groups[k] if unchanged(entries[i])]
            progress(f'{LABELS.get(stage,"Fotos – exakte Kopien")}: {k+1}/{len(groups)} Dateigrößen')
            if len(ids)>1:
                hashes=defaultdict(list)
                for i in ids:
                    check(stop)
                    try:
                        h=s['hashes'].get(str(i))
                        if h is None:h=digest(entries[i]['path'],stop);s['hashes'][str(i)]=h
                        if not unchanged(entries[i]):raise OSError('Datei verändert')
                        hashes[h].append(i)
                    except OSError as exc:error(i,exc)
                for members in hashes.values():
                    if len(members)<2:continue
                    first=entries[members[0]]
                    try:
                        if kind=='Video':reader.info(first);reader.release()
                        else:
                            from PIL import Image,ImageOps
                            with Image.open(first['path']) as im:first['w'],first['h']=ImageOps.exif_transpose(im).size
                        for i in members:entries[i].update(w=first['w'],h=first['h'],duration=first['duration'])
                    except (OSError,ValueError) as exc:error(members[0],exc)
                    for n,a in enumerate(members):
                        for b in members[n+1:]:put(a,b,'Exakt',100)
            s['cursor'][stage]=k+1;tick()
    def photos():
        ids=[i for i,e in enumerate(entries) if e['kind']=='Foto' and unchanged(e)]
        ee=[entries[i] for i in ids];local=[];exact=set();hashes={}
        for k,i in enumerate(ids):
            if str(i) in s['hashes']:hashes[k]=s['hashes'][str(i)]
        errors=visual_scan(ee,exact,hashes,local,stop,progress,check,photo,video,video_match,close,cache,unchanged)
        for p in local:put(ids[p['a']],ids[p['b']],p['kind'],p['score'])
        for msg in errors:
            if msg not in data['errors']:data['errors'].append(msg)
    def video_stage(stage):
        ids=[i for i,e in enumerate(entries) if e['kind']=='Video']
        n=len(ids);total=n*(n-1)//2
        # Probe each file header, without decoding the entire stream.
        for pos,i in enumerate(ids):
            check(stop)
            if not unchanged(entries[i]):continue
            try:reader.info(entries[i])
            except (OSError,ValueError) as exc:error(i,exc)
            reader.release();tick()
        start=s['cursor'].get(stage,0);k=0
        for ai,i in enumerate(ids):
            for j in ids[ai+1:]:
                k+=1
                if k<=start:continue
                check(stop)
                a,b=entries[i],entries[j]
                progress(f'Stufe {stage} – {LABELS[stage]}: {k}/{total} Vergleiche | {Path(a["path"]).name}')
                old=bypair.get((i,j))
                skip=(not unchanged(a) or not unchanged(b) or (old and old['kind']=='Exakt'))
                if stage=='4' and old and rank.get(old['kind'],0)>=40:skip=True
                if not skip:
                    try:
                        if stage=='2':r=full_match(a,b,reader)
                        elif stage in ('3a','3b'):
                            hint=(old['offset_b']-old['offset_a']) if old and old['kind']=='Video-Kürzung 3a' else None
                            r=trim_match(a,b,reader,stage=='3b',hint)
                        else:
                            reader.release()
                            r=video_match(dense_for(i),dense_for(j),stop)
                        if r and unchanged(a) and unchanged(b):
                            x,y,ratio,span=r
                            label='Ähnliches Video' if stage=='4' and abs(a['duration']-b['duration'])<=1.5 else KINDS[stage]
                            put(i,j,label,round(ratio*100),x,y,span)
                    except (OSError,ValueError,cv2.error) as exc:error(i,exc)
                    finally:reader.release()
                s['cursor'][stage]=k;tick()
    try:
        # Photos retain their previous independent exact + visual setting.
        if not s.get('photo_exact'):
            exact_stage('Foto','photo_exact');s['photo_exact']=True;tick(True)
        order=(['1'] if '1' in options else [])+(['photo'] if visual else [])+[x for x in STAGES[1:] if x in options]
        for stage in order:
            check(stop)
            if stage in s['done']:continue
            progress(f'Stufe {stage}: {LABELS[stage]}')
            if stage=='1':exact_stage('Video','1')
            elif stage=='photo':photos()
            else:video_stage(stage)
            s['done'].append(stage);tick(True)
        return 'done'
    except Cancelled:
        return 'paused'
    finally:
        reader.checkpoint();sync();checkpoint(data,True)


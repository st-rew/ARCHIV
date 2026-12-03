import os, stat, hashlib, math, threading
from collections import defaultdict, Counter
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageOps

PHOTOS={'.jpg','.jpeg','.png','.bmp','.webp','.tif','.tiff','.gif'}
VIDEOS={'.mp4','.mov','.avi','.mkv','.wmv','.m4v','.webm','.mpg','.mpeg','.mts','.m2ts','.3gp'}
class Cancelled(Exception): pass
def check(stop):
    if stop.is_set(): raise Cancelled()
def digest(path, stop):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        while True:
            check(stop)
            b=f.read(4*1024*1024)
            if not b: break
            h.update(b)
    return h.hexdigest()
def signature(rgb):
    small=cv2.resize(rgb,(32,32),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(small,cv2.COLOR_RGB2GRAY).astype(np.float32)
    d=cv2.dct(gray)[:8,:8].flatten()[1:]
    bits=0
    for v in d>np.median(d): bits=(bits<<1)|int(v)
    # Spatial color means guard against unrelated frames with similar structure.
    colors=cv2.resize(small,(3,3),interpolation=cv2.INTER_AREA).flatten()
    return [bits,[int(x) for x in colors]]
def close(a,b,threshold=8):
    return (a[0]^b[0]).bit_count()<=threshold and sum(abs(x-y) for x,y in zip(a[1],b[1]))/27<=24
def photo(path):
    with Image.open(path) as im:
        im=ImageOps.exif_transpose(im).convert('RGB')
        w,h=im.size
        im.thumbnail((512,512))
        return signature(np.asarray(im)),w,h
def video(path,stop):
    cap=cv2.VideoCapture(path)
    try:
        if not cap.isOpened(): raise ValueError('Video nicht lesbar')
        fps=cap.get(cv2.CAP_PROP_FPS)
        n=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not math.isfinite(fps) or fps<=0 or not math.isfinite(n) or n<=0: raise ValueError('Keine gültige Laufzeit')
        duration=n/fps
        w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        sig=[]
        # Half-second samples, preserve time alignment even if decoding fails.
        for i in range(math.ceil(duration*2)):
            check(stop)
            cap.set(cv2.CAP_PROP_POS_MSEC,i*500)
            ok,frame=cap.read()
            if ok: sig.append(signature(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)))
            else: sig.append(None)
        if not any(x is not None for x in sig): raise ValueError('Keine Videobilder lesbar')
        return sig,w,h,duration
    finally: cap.release()
def video_match(a,b,stop):
    # Compare ordered sequences over the entire shorter clip. Half-second offset grid.
    if len(a)>len(b):
        r=video_match(b,a,stop)
        return None if r is None else (r[1],r[0],r[2],r[3])
    if len(a)<8 or not b: return None
    # Seed with distinctive, spaced frames; candidate offsets then verify all samples.
    seeds=[i for i in sorted(set(int(k*(len(a)-1)/8) for k in range(9))) if a[i] is not None]
    if len(seeds)<5: return None
    votes=Counter()
    for i in seeds:
        check(stop)
        for j,s in enumerate(b):
            if s is not None and close(a[i],s,10):
                delta=j-i
                if -2<=delta<=len(b)-len(a)+2: votes[delta]+=1
    best=None
    for delta,votes_n in votes.most_common(30):
        check(stop)
        if votes_n<4: break
        good=[]
        for i,s in enumerate(a):
            if i%1024==0: check(stop)
            j=i+delta
            if s is not None and 0<=j<len(b) and b[j] is not None and close(s,b[j],10):
                good.append(i)
        ratio=len(good)/len(a)
        # Reject static scenes, title cards and very short evidence.
        unique=[]
        for i in good:
            if all(not close(a[i],s,5) for s in unique): unique.append(a[i])
            if len(unique)>=4: break
        if ratio>=.85 and len(unique)>=4 and (best is None or ratio>best[2]):
            best=(max(0,-delta)*.5,max(0,delta)*.5,ratio,min(len(a),len(b))*.5)
    return best
def scan(roots,stop,progress=lambda s:None,visual=True):
    entries=[]; errors=[]; seen=set(); inode=set()
    for root in roots:
        check(stop)
        for base,dirs,names in os.walk(root,followlinks=False,onerror=lambda e:errors.append(str(e))):
            check(stop)
            safe=[]
            for d in dirs:
                try:
                    p=os.path.join(base,d); s=os.lstat(p)
                    if not (getattr(s,'st_file_attributes',0)&0x400) and not os.path.islink(p): safe.append(d)
                except OSError as e: errors.append(str(e))
            dirs[:]=safe
            for name in names:
                p=os.path.abspath(os.path.join(base,name)); ext=Path(p).suffix.lower()
                if ext not in PHOTOS|VIDEOS: continue
                try:
                    st=os.lstat(p); key=os.path.normcase(os.path.realpath(p))
                    if key in seen or not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: continue
                    ident=(st.st_dev,st.st_ino)
                    if st.st_ino and ident in inode: continue
                    seen.add(key); inode.add(ident)
                    entries.append(dict(path=p,size=st.st_size,mtime=st.st_mtime_ns,kind='Foto' if ext in PHOTOS else 'Video',w=0,h=0,duration=0))
                except OSError as e: errors.append(str(e))
    progress(f'{len(entries)} Medien gefunden; exakte Prüfung...')
    groups=defaultdict(list); pairs=[]; exact=set()
    for i,e in enumerate(entries): groups[e['size']].append(i)
    for ids in groups.values():
        if len(ids)<2: continue
        hashes=defaultdict(list)
        for i in ids:
            check(stop)
            try:
                h=digest(entries[i]['path'],stop)
                for j in hashes[h]:
                    pairs.append(dict(a=j,b=i,kind='Exakt',score=100,offset_a=0,offset_b=0,span=0))
                    exact.add((j,i))
                hashes[h].append(i)
            except OSError as e: errors.append(str(e))
    if visual:
        sigs={}
        for i,e in enumerate(entries):
            check(stop); progress(f'Inhalt analysieren: {i+1}/{len(entries)} – {Path(e["path"]).name}')
            try:
                if e['kind']=='Foto': s,w,h=photo(e['path']); dur=0
                else: s,w,h,dur=video(e['path'],stop)
                e.update(w=w,h=h,duration=dur); sigs[i]=s
            except Cancelled: raise
            except Exception as err: errors.append(f'{e["path"]}: {err}')
        for i,a in enumerate(entries):
            check(stop); progress(f'Inhalte vergleichen: {i+1}/{len(entries)}')
            if i not in sigs: continue
            for j in range(i+1,len(entries)):
                check(stop)
                b=entries[j]
                if (i,j) in exact or a['kind']!=b['kind'] or j not in sigs: continue
                if a['kind']=='Foto':
                    if close(sigs[i],sigs[j]):
                        pairs.append(dict(a=i,b=j,kind='Ähnliches Foto',score=None,offset_a=0,offset_b=0,span=0))
                else:
                    m=video_match(sigs[i],sigs[j],stop)
                    if m:
                        x,y,ratio,span=m
                        pairs.append(dict(a=i,b=j,kind='Video-Teilinhalte' if abs(a['duration']-b['duration'])>1.5 else 'Ähnliches Video',score=round(ratio*100),offset_a=x,offset_b=y,span=span))
    return dict(entries=entries,pairs=pairs,errors=errors)
def unchanged(e):
    try:
        s=os.lstat(e['path'])
        return stat.S_ISREG(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400 and s.st_size==e['size'] and s.st_mtime_ns==e['mtime']
    except OSError: return False
def deletion_plan(data,marked):
    # Every selected path must have at least one directly matched, unselected, unchanged partner.
    # No trust in saved result alone: exact hashes are rechecked prior to recycle.
    entries=data['entries']; partners=defaultdict(list)
    for p in data['pairs']:
        partners[p['a']].append((p['b'],p['kind']))
        partners[p['b']].append((p['a'],p['kind']))
    plan=[]
    for i in sorted(marked):
        e=entries[i]
        if not unchanged(e): raise ValueError(f'Datei verändert oder nicht verfügbar: {e["path"]}')
        candidates=[(j,k) for j,k in partners[i] if j not in marked and unchanged(entries[j])]
        if not candidates: raise ValueError(f'Kein unveränderter, unmarkierter direkter Treffer für: {e["path"]}')
        # A visual partner cannot justify deletion of a longer clip if shorter partner lacks its contents.
        valid=[]
        for j,k in candidates:
            if k=='Exakt':
                if digest(e['path'],threading.Event())==digest(entries[j]['path'],threading.Event()): valid.append(j)
            elif e['kind']=='Foto' or entries[j]['duration']+1.0>=e['duration']: valid.append(j)
        if not valid: raise ValueError(f'Kein ausreichend vollständiger verbleibender Treffer: {e["path"]}')
        plan.append(e['path'])
    return plan

def rename_media(entry, new_stem):
    """Rename in place, keeping the extension. Never replace an existing file."""
    import re
    old=Path(entry['path'])
    if not isinstance(new_stem,str) or not new_stem or new_stem!=new_stem.strip() or new_stem.endswith('.'):
        raise ValueError('Bitte einen gültigen Dateinamen ohne führende oder nachgestellte Leerzeichen/Punkte eingeben.')
    if any(ord(c)<32 or c in '<>:"/\\|?*' for c in new_stem):
        raise ValueError('Der Name enthält unter Windows unzulässige Zeichen.')
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)',new_stem.split('.')[0].rstrip(' ')):
        raise ValueError('Dieser Dateiname ist unter Windows reserviert.')
    if not unchanged(entry):
        raise ValueError('Die Datei wurde verändert oder ist nicht mehr verfügbar. Bitte erneut suchen.')
    target=old.with_name(new_stem+old.suffix)
    if str(target)==str(old): return str(old)
    if os.path.lexists(target):
        raise FileExistsError('Der Name existiert bereits. Es wird nichts überschrieben.')
    if os.name!='nt': raise OSError('Umbenennen nur unter Windows verfügbar.')
    # On Windows os.rename fails if the destination exists, including races.
    os.rename(old,target)
    entry['path']=str(target)
    return str(target)

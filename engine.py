import os, stat, hashlib, math, threading
from collections import defaultdict, Counter
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageOps
from video_fast import sample_video, match_video, visual_scan
from photo_match import fingerprint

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
    return fingerprint(path,signature)
def video(path,stop):
    return sample_video(path,stop,signature,check)
def video_match(a,b,stop):
    return match_video(a,b,stop,check,close)
def collect_media(roots,stop):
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
    return entries,errors

def scan(roots,stop,progress=lambda s:None,visual=True,cache_path=None):
    entries,errors=collect_media(roots,stop)
    progress(f'{len(entries)} Medien gefunden; exakte Prüfung...')
    groups=defaultdict(list); pairs=[]; exact=set(); all_hashes={}
    for i,e in enumerate(entries): groups[e['size']].append(i)
    for ids in groups.values():
        if len(ids)<2: continue
        hashes=defaultdict(list)
        for i in ids:
            check(stop)
            try:
                h=digest(entries[i]['path'],stop)
                if not unchanged(entries[i]): raise OSError('Datei während der Prüfung verändert')
                all_hashes[i]=h
                for j in hashes[h]:
                    pairs.append(dict(a=j,b=i,kind='Exakt',score=100,offset_a=0,offset_b=0,span=0))
                    exact.add((j,i))
                hashes[h].append(i)
            except OSError as e: errors.append(str(e))
    if visual:
        errors.extend(visual_scan(entries,exact,all_hashes,pairs,stop,progress,check,photo,video,video_match,close,cache_path,unchanged))
    return dict(entries=entries,pairs=pairs,errors=errors)
def unchanged(e):
    try:
        s=os.lstat(e['path'])
        return stat.S_ISREG(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400 and s.st_size==e['size'] and s.st_mtime_ns==e['mtime']
    except OSError: return False
class DeletionBlocked(ValueError):
    def __init__(self,issues):
        self.issues=issues
        super().__init__('\n'.join(reason for _,reason in issues))

def deletion_plan(data,marked,verify_hashes=True):
    # Every selected path must have at least one directly matched, unselected, unchanged partner.
    # No trust in saved result alone: exact hashes are rechecked prior to recycle.
    entries=data['entries']; partners=defaultdict(list)
    for p in data['pairs']:
        partners[p['a']].append((p['b'],p['kind']))
        partners[p['b']].append((p['a'],p['kind']))
    plan=[];issues=[];verified={};valid_files={}
    def is_valid(i):
        if i not in valid_files:valid_files[i]=unchanged(entries[i])
        return valid_files[i]
    def sha(i):
        if i not in verified:verified[i]=digest(entries[i]['path'],threading.Event())
        return verified[i]
    for i in sorted(marked):
        e=entries[i]
        if not is_valid(i):
            issues.append((i,'Datei verändert oder nicht verfügbar'));continue
        candidates=[(j,k) for j,k in partners[i] if j not in marked and is_valid(j)]
        if not candidates:
            issues.append((i,'Kein unveränderter, unmarkierter direkter Treffer'));continue
        valid=False
        for j,k in candidates:
            if k=='Exakt':
                try:
                    if not verify_hashes or sha(i)==sha(j):valid=True;break
                except OSError:continue
            elif e['kind']=='Foto' or entries[j]['duration']+1.0>=e['duration']:
                valid=True;break
        if not valid:
            issues.append((i,'Kein ausreichend vollständiger oder bestätigter verbleibender Treffer'));continue
        plan.append(e['path'])
    if issues:raise DeletionBlocked(issues)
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

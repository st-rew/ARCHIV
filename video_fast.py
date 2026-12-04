"""Sequential half-second sampling and vectorized temporal matching."""
import math
from collections import Counter
import cv2
import numpy as np
from photo_match import PreparedPhoto, PhotoIndex


def sample_video(path, stop, signature, check, resume=None, save_partial=None):
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            raise ValueError('Video nicht lesbar')
        fps = cap.get(cv2.CAP_PROP_FPS)
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not math.isfinite(fps) or fps <= 0 or not math.isfinite(n) or n <= 0:
            raise ValueError('Keine gültige Laufzeit')
        duration = n / fps
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        count = math.ceil(duration * 2)
        sig = list(resume or [])[:count]
        current = -1
        last = None
        if sig and len(sig)<count:
            target=min(int(n)-1,int(len(sig)*fps/2+.5))
            cap.set(cv2.CAP_PROP_POS_FRAMES,target)
            if abs(cap.get(cv2.CAP_PROP_POS_FRAMES)-target)<.5:current=target-1
            else:cap.set(cv2.CAP_PROP_POS_FRAMES,0)
        for i in range(len(sig),count):
            check(stop)
            target = min(int(n)-1, int(i * fps / 2 + .5))
            while current < target:
                check(stop)
                if not cap.grab():
                    # Recover from unsupported or damaged sequential streams.
                    cap.set(cv2.CAP_PROP_POS_MSEC, i * 500)
                    ok, frame = cap.read()
                    current = target
                    last = signature(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)) if ok else None
                    break
                current += 1
                if current == target:
                    ok, frame = cap.retrieve()
                    last = signature(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)) if ok else None
            sig.append(last)
            if save_partial is not None and len(sig)%300==0:save_partial(sig)
        if not any(x is not None for x in sig):
            raise ValueError('Keine Videobilder lesbar')
        return sig, w, h, duration
    finally:
        cap.release()
        if save_partial is not None and 'sig' in locals():save_partial(sig)


class PreparedVideo:
    def __init__(self, seq):
        self.valid = np.array([s is not None for s in seq], dtype=bool)
        self.bits = np.array([s[0] if s is not None else 0 for s in seq], dtype=np.uint64)
        self.colors = np.array([s[1] if s is not None else [0]*27 for s in seq], dtype=np.uint8).reshape(-1,27)

    def __len__(self):
        return len(self.bits)

    def frame(self, i):
        return [int(self.bits[i]), self.colors[i].tolist()]


def match_video(a, b, stop, check, close):
    a = a if isinstance(a, PreparedVideo) else PreparedVideo(a)
    b = b if isinstance(b, PreparedVideo) else PreparedVideo(b)
    if len(a) > len(b):
        r = match_video(b, a, stop, check, close)
        return None if r is None else (r[1], r[0], r[2], r[3])
    if len(a) < 8 or not len(b):
        return None
    seeds = [i for i in sorted(set(int(k*(len(a)-1)/8) for k in range(9))) if a.valid[i]]
    if len(seeds) < 5:
        return None
    votes = Counter()
    for i in seeds:
        check(stop)
        lo = max(0, i-2)
        hi = min(len(b), i+len(b)-len(a)+3)
        # Only offsets that can contain the complete shorter clip are eligible.
        for start in range(lo, hi, 16384):
            check(stop)
            end = min(hi, start+16384)
            ids = np.flatnonzero(b.valid[start:end] & (np.bitwise_count(a.bits[i] ^ b.bits[start:end]) <= 10)) + start
            if len(ids):
                ids = ids[np.abs(np.subtract(b.colors[ids],a.colors[i],dtype=np.int16)).sum(axis=1) <= 648]
                votes.update(int(j)-i for j in ids)
    best = None
    for delta, votes_n in votes.most_common(30):
        check(stop)
        if votes_n < 4:
            break
        lo = max(0, -delta)
        hi = min(len(a), len(b)-delta)
        good = []
        for start in range(lo, hi, 16384):
            check(stop)
            end = min(hi, start+16384)
            ids = np.flatnonzero(a.valid[start:end] & b.valid[start+delta:end+delta] & (np.bitwise_count(a.bits[start:end] ^ b.bits[start+delta:end+delta]) <= 10)) + start
            if len(ids):
                ids = ids[np.abs(np.subtract(a.colors[ids],b.colors[ids+delta],dtype=np.int16)).sum(axis=1) <= 648]
                good.extend(ids.tolist())
        ratio = len(good)/len(a)
        if ratio < .85:
            continue
        unique = []
        for i in good:
            frame = a.frame(i)
            if all(not close(frame, s, 5) for s in unique):
                unique.append(frame)
            if len(unique) >= 4:
                break
        if len(unique) >= 4 and (best is None or ratio > best[2]):
            best = (max(0,-delta)*.5, max(0,delta)*.5, ratio, min(len(a),len(b))*.5)
    return best


def visual_scan(entries, exact, hashes, pairs, stop, progress, check, photo, video, match, close, cache_path=None, unchanged=None):
    """One content analysis per exact byte-identical group, optional local cache."""
    import json
    import os
    import hashlib
    from pathlib import Path
    groups = {}
    for i, e in enumerate(entries):
        key = (e['kind'], hashes[i]) if i in hashes else ('unique', i)
        groups.setdefault(key, []).append(i)
    errors = []
    cache = None
    if cache_path is not None:
        try:
            cache = Path(cache_path)
            cache.mkdir(parents=True, exist_ok=True)
        except OSError as err:
            cache = None
            errors.append(f'Analysecache nicht verfügbar: {err}')
    def fingerprint(e, content_hash):
        key = os.path.normcase(os.path.abspath(e['path']))
        meta = [key, e['size'], e['mtime'], e['kind'], content_hash]
        dest = cache / (hashlib.sha256(os.fsencode(key)).hexdigest()+'.json') if cache is not None else None
        version=2 if e['kind']=='Foto' else 1
        if dest is not None:
            try:
                saved = json.loads(dest.read_text(encoding='utf-8'))
                if saved['version']==version and saved['meta']==meta:
                    sig,w,h,dur = saved['payload']
                    if e['kind']=='Video': PreparedVideo(sig)
                    else: PreparedPhoto(sig)
                    return sig,w,h,dur
            except (OSError, ValueError, TypeError, KeyError, OverflowError):
                pass
        if e['kind']=='Foto':
            sig,w,h=photo(e['path']); dur=0
        else:
            sig,w,h,dur=video(e['path'],stop)
        if unchanged is not None and not unchanged(e):
            raise ValueError('Datei während der Analyse verändert')
        if dest is not None:
            tmp = dest.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(dict(version=version,meta=meta,payload=[sig,w,h,dur]),separators=(',',':')),encoding='utf-8')
                tmp.replace(dest)
            except OSError:
                pass
        return sig,w,h,dur
    sigs = []
    for n, ids in enumerate(groups.values(),1):
        check(stop)
        e=entries[ids[0]]
        progress(f'Inhalt analysieren: {n}/{len(groups)} unterschiedliche Dateien – {Path(e["path"]).name}')
        try:
            if unchanged is not None and not unchanged(e):
                raise ValueError('Datei während der Suche verändert')
            sig,w,h,dur=fingerprint(e, hashes.get(ids[0]))
            if unchanged is not None and not unchanged(e):
                raise ValueError('Datei während der Analyse verändert')
            ids=[i for i in ids if unchanged is None or unchanged(entries[i])]
            if not ids: continue
            for i in ids: entries[i].update(w=w,h=h,duration=dur)
            sigs.append((ids,e['kind'],PreparedVideo(sig) if e['kind']=='Video' else PreparedPhoto(sig)))
            del sig
        except Exception as err:
            check(stop)
            errors.append(f'{e["path"]}: {err}')
    by_kind = {'Foto':[], 'Video':[]}
    for item in sigs: by_kind[item[1]].append(item)
    for kind, items in by_kind.items():
        index=PhotoIndex(items) if kind=='Foto' and items else None
        for i,(aa,_,sa) in enumerate(items):
            check(stop)
            progress(f'{kind}: Inhalte vergleichen {i+1}/{len(items)}')
            hits=index.matches(i,stop,check) if index is not None else None
            for j in (hits if hits is not None else range(i+1,len(items))):
                check(stop)
                bb,_,sb=items[j]
                if kind=='Foto':
                    label,score=hits[j]; x=y=span=0
                else:
                    m=match(sa,sb,stop)
                    if not m: continue
                    x,y,ratio,span=m; score=round(ratio*100)
                    label='Video-Teilinhalte' if abs(entries[aa[0]]['duration']-entries[bb[0]]['duration'])>1.5 else 'Ähnliches Video'
                for a in aa:
                    for b in bb:
                        check(stop)
                        if a<b:
                            if (a,b) not in exact: pairs.append(dict(a=a,b=b,kind=label,score=score,offset_a=x,offset_b=y,span=span))
                        elif (b,a) not in exact:
                            pairs.append(dict(a=b,b=a,kind=label,score=score,offset_a=y,offset_b=x,span=span))
    return errors

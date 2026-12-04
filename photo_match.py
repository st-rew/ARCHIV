"""Photo fingerprints with exact pixel identity, mirror/rotation matching and visual verification."""
import hashlib
import cv2
import numpy as np
from PIL import Image, ImageOps

def fingerprint(path,signature):
    with Image.open(path) as raw:
        im=ImageOps.exif_transpose(raw).convert('RGB')
        w,h=im.size
        # The complete decoded RGB image, not the compressed file bytes.
        exact=hashlib.sha256(f'{w}x{h}:'.encode()+im.tobytes()).hexdigest()
        im.thumbnail((512,512))
        rgb=np.asarray(im)
        tiny=cv2.resize(rgb,(32,32),interpolation=cv2.INTER_AREA)
        variants=[]
        for k in range(4):
            turned=np.rot90(tiny,k)
            for x in (turned,np.fliplr(turned)):
                a=np.ascontiguousarray(x)
                s=signature(a)
                variants.append([s[0],s[1]])
        # One normalized image is sufficient; transforms are applied on demand.
        return dict(pixel=exact,variants=variants,grid=tiny.tobytes().hex(),aspect=w/h),w,h

class PreparedPhoto:
    def __init__(self,s):
        self.pixel=s['pixel']
        self.bits=np.array([v[0] for v in s['variants']],dtype=np.uint64)
        self.colors=np.array([v[1] for v in s['variants']],dtype=np.int16).reshape(8,27)
        self.grid=np.frombuffer(bytes.fromhex(s['grid']),dtype=np.uint8).reshape(32,32,3)
        self.aspect=float(s['aspect'])
        if len(self.bits)!=8 or not np.isfinite(self.aspect) or self.aspect<=0:
            raise ValueError('Ungültiger Foto-Fingerabdruck')

class PhotoIndex:
    def __init__(self,items):
        self.photos=[x[2] for x in items]
        self.bits=np.array([p.bits[0] for p in self.photos],dtype=np.uint64)
        self.colors=np.array([p.colors[0] for p in self.photos],dtype=np.int16).reshape(-1,27)
        self.aspects=np.array([p.aspect for p in self.photos])
        self.pixel={}
        for i,p in enumerate(self.photos):self.pixel.setdefault(p.pixel,[]).append(i)

    def matches(self,i,stop,check):
        a=self.photos[i];n=len(self.photos)
        result={j:('Identischer Bildinhalt',100) for j in self.pixel[a.pixel] if j>i}
        for v in range(8):
            check(stop)
            ham=np.bitwise_count(a.bits[v]^self.bits[i+1:])
            # Keep previous direct phash/color matches; allow some more hash
            # variation only with stricter normalized pixel verification.
            cand=np.flatnonzero(ham<=16)+i+1
            if not len(cand):continue
            cd=np.abs(self.colors[cand]-a.colors[v]).sum(axis=1)
            cand=cand[cd<=648]
            grid=np.rot90(a.grid,v//2)
            if v%2:grid=np.fliplr(grid)
            grid=grid.astype(np.int16)
            aspect=a.aspect if (v//2)%2==0 else 1/a.aspect
            for j in cand.tolist():
                if j in result:continue
                h=int(ham[j-i-1])
                # Retain old direct matches; for transformed and relaxed
                # matches check actual color pixels and aspect ratio as well.
                if v==0 and h<=8:
                    result[j]=('Ähnliches Foto',None);continue
                b=self.photos[j]
                if max(aspect/b.aspect,b.aspect/aspect)>1.15:continue
                mae=float(np.abs(grid-b.grid.astype(np.int16)).mean())
                if (h<=10 and mae<=18) or (h<=16 and mae<=8):
                    result[j]=('Ähnliches Foto',None)
        return result

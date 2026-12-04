import tempfile,unittest,threading,shutil
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps,PngImagePlugin
from engine import scan,deletion_plan,DeletionBlocked
from grouping import make_groups

class PhotoTest(unittest.TestCase):
    def test_pixel_mirror_rotation_resize(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);rng=np.random.default_rng(16)
            im=Image.fromarray(rng.integers(0,256,(30,40,3),dtype=np.uint8)).resize((800,600),Image.Resampling.NEAREST)
            im.save(p/'original.png')
            meta=PngImagePlugin.PngInfo();meta.add_text('test','different metadata')
            im.save(p/'same.png',pnginfo=meta)
            ImageOps.mirror(im).save(p/'mirror.png')
            im.transpose(Image.Transpose.ROTATE_90).save(p/'rotated.png')
            im.resize((400,300)).save(p/'small.jpg',quality=90)
            Image.fromarray(rng.integers(0,256,(30,40,3),dtype=np.uint8)).resize((800,600),Image.Resampling.NEAREST).save(p/'other.png')
            r=scan([d],threading.Event(),cache_path=p/'cache')
            names={i:Path(e['path']).name for i,e in enumerate(r['entries'])}
            hits={frozenset((names[x['a']],names[x['b']])):x['kind'] for x in r['pairs']}
            self.assertEqual(hits[frozenset(('original.png','same.png'))],'Identischer Bildinhalt')
            for n in ('mirror.png','rotated.png','small.jpg'):self.assertIn(frozenset(('original.png',n)),hits)
            self.assertFalse(any('other.png' in x for x in hits))
            r2=scan([d],threading.Event(),cache_path=p/'cache')
            self.assertEqual(r['pairs'],r2['pairs'])
    def test_resolution_priority(self):
        entries=[dict(path='0',kind='Foto',size=1000,w=800,h=600,duration=0),dict(path='1',kind='Foto',size=100,w=1600,h=1200,duration=0)]
        p=dict(a=0,b=1,kind='Ähnliches Foto',score=None,offset_a=0,offset_b=0,span=0)
        g,_=make_groups(dict(entries=entries,pairs=[p]),lambda _:True)
        self.assertEqual(g[0]['members'],[1,0])
    def test_all_blockers(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for i in range(3):
                f=p/f'{i}.png';Image.new('RGB',(16,16),(i*100,50,90)).save(f);shutil.copyfile(f,p/f'{i}-copy.png')
            r=scan([d],threading.Event(),visual=False);marked=set(range(6))
            with self.assertRaises(DeletionBlocked) as cm:deletion_plan(r,marked,verify_hashes=False)
            self.assertEqual({i for i,_ in cm.exception.issues},marked)
            self.assertEqual(len(list(p.glob('*.png'))),6)

if __name__=='__main__':unittest.main()

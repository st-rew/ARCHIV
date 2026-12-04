import tempfile, unittest, threading, shutil, os
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from engine import scan, deletion_plan, video_match, signature, Cancelled, rename_media
class Tests(unittest.TestCase):
    def test_exact_and_resize(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);rng=np.random.default_rng(42)
            # Distinct large blocks survive resize and JPEG compression.
            rgb=cv2.resize(rng.integers(0,256,(12,12,3),dtype=np.uint8),(240,240),interpolation=cv2.INTER_NEAREST)
            Image.fromarray(rgb).save(p/'a.png');shutil.copyfile(p/'a.png',p/'renamed.png')
            Image.fromarray(rgb).resize((120,120)).save(p/'smaller.jpg',quality=90)
            Image.fromarray(255-rgb).save(p/'different.png')
            r=scan([d,d],threading.Event());self.assertEqual(len(r['entries']),4)
            self.assertEqual(sum(x['kind']=='Exakt' for x in r['pairs']),1)
            self.assertGreaterEqual(sum(x['kind']=='Ähnliches Foto' for x in r['pairs']),1)
            exact=next(x for x in r['pairs'] if x['kind']=='Exakt')
            self.assertEqual(len(deletion_plan(r,{exact['a']})),1)
            with self.assertRaises(ValueError):deletion_plan(r,set(range(len(r['entries']))))
    def test_video_clip_real(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);rng=np.random.default_rng(4)
            frames=[cv2.resize(rng.integers(0,256,(12,12,3),dtype=np.uint8),(160,120),interpolation=cv2.INTER_NEAREST) for _ in range(20)]
            def write(path,seq,w,h):
                out=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'MJPG'),4,(w,h))
                self.assertTrue(out.isOpened())
                for fr in seq:
                    for _ in range(4):out.write(cv2.resize(fr,(w,h)))
                out.release()
            write(p/'full.avi',frames,160,120);write(p/'clip.avi',frames[5:15],80,60)
            write(p/'other.avi',[255-f for f in frames],160,120)
            r=scan([d],threading.Event())
            matches=[x for x in r['pairs'] if x['kind']=='Video-Teilinhalte']
            self.assertEqual(len(matches),1,r)
            m=matches[0];self.assertAlmostEqual(max(m['offset_a'],m['offset_b']),5,delta=.5)
            self.assertGreaterEqual(m['score'],85)
    @unittest.skipUnless(os.name=='nt','Windows rename semantics')
    def test_rename_safely(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'a').mkdir(); (p/'b').mkdir()
            first=p/'a'/'Bild 1.jpg'; other=p/'b'/'Bild 1.jpg'
            Image.new('RGB',(16,16),(10,20,30)).save(first);shutil.copyfile(first,other)
            collision=p/'a'/'Vorhanden.jpg';collision.write_bytes(b'untouched')
            result=scan([d],threading.Event(),visual=False)
            entry=next(e for e in result['entries'] if e['path']==str(first))
            data=first.read_bytes()
            for invalid in ('','..','CON','a/b','a\\b','x:bad','trail.',' N'):
                with self.assertRaises(ValueError):rename_media(entry,invalid)
            with self.assertRaises(FileExistsError):rename_media(entry,'Vorhanden')
            self.assertEqual(collision.read_bytes(),b'untouched')
            new=Path(rename_media(entry,'Bild 2'))
            self.assertFalse(first.exists()); self.assertTrue(other.exists())
            self.assertEqual(new.read_bytes(),data)
            self.assertEqual(entry['path'],str(new))
            self.assertEqual(new.suffix,'.jpg')
            self.assertEqual(other.read_bytes(),data)
    def test_video_cache_and_exact_reuse(self):
        import engine
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);rng=np.random.default_rng(59)
            for i in range(3):
                path=p/f'original{i}.avi'
                out=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'MJPG'),4,(80,60))
                self.assertTrue(out.isOpened())
                for j in range(40):
                    out.write(cv2.resize(rng.integers(0,256,(10,10,3),dtype=np.uint8),(80,60),interpolation=cv2.INTER_NEAREST))
                out.release()
                shutil.copyfile(path,p/f'copy{i}.avi')
            with patch.object(engine,'video',wraps=engine.video) as decode:
                a=scan([d],threading.Event(),cache_path=p/'cache')
                self.assertEqual(len(a['entries']),6)
                self.assertEqual(sum(x['kind']=='Exakt' for x in a['pairs']),3)
                self.assertEqual(decode.call_count,3)
                b=scan([d],threading.Event(),cache_path=p/'cache')
                self.assertEqual(decode.call_count,3)
                self.assertEqual(a['pairs'],b['pairs'])
                files=list((p/'cache').glob('*.json'))
                self.assertEqual(len(files),3)
                files[0].write_text('invalid',encoding='utf-8')
                c=scan([d],threading.Event(),cache_path=p/'cache')
                self.assertEqual(decode.call_count,4)
                self.assertEqual(a['pairs'],c['pairs'])
    def test_cancel(self):
        stop=threading.Event();stop.set()
        with self.assertRaises(Cancelled):scan(['.'],stop)
if __name__=='__main__':unittest.main()

import tempfile,unittest,threading,copy,os
from pathlib import Path
import cv2,numpy as np
from engine import collect_media,scan,signature,check,Cancelled,deletion_plan
from staged_search import init_data,run_stages
from video_sparse import VideoSamples,full_match,trim_match
from video_fast import sample_video

def make(path,frames,w=96,h=64):
    out=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'MJPG'),4,(w,h))
    if not out.isOpened():raise RuntimeError('Testvideo nicht schreibbar')
    try:
        for fr in frames:
            for _ in range(4):out.write(cv2.resize(fr,(w,h),interpolation=cv2.INTER_NEAREST))
    finally:out.release()

def fake_frames():
    rng=np.random.default_rng(42)
    return [cv2.resize(rng.integers(0,256,(8,12,3),dtype=np.uint8),(96,64),interpolation=cv2.INTER_NEAREST) for _ in range(30)]

class StageTest(unittest.TestCase):
    def test_select_pause_resume_add_remove(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);media=root/'media';media.mkdir();cache=root/'cache';frames=fake_frames()
            make(media/'full.avi',frames);shutil.copyfile(media/'full.avi',media/'copy.avi')
            make(media/'small.avi',frames,48,32);make(media/'trim.avi',frames[5:25]);make(media/'excerpt.avi',frames[11:19])
            make(media/'other.avi',[255-f for f in frames])
            stop=threading.Event()
            entries,errors=collect_media([media],stop);data=init_data(entries,errors,[str(media)],['1','2'],False)
            names={Path(e['path']).name:i for i,e in enumerate(entries)}
            def pair(x,y):
                return next((p for p in data['pairs'] if {p['a'],p['b']}=={names[x],names[y]}),None)
            snapshots=[]
            def snap(d,force):
                snapshots.append(copy.deepcopy(d))
                if '1' in d['search']['done']:stop.set()
            result=run_stages(data,stop,lambda s:None,snap,cache,['1','2'],False)
            self.assertEqual(result,'paused');self.assertEqual(data['search']['done'],['1'])
            self.assertEqual(pair('full.avi','copy.avi')['kind'],'Exakt')
            self.assertIsNone(pair('full.avi','small.avi'))
            # Simulate the pause-time user deleting a confirmed exact copy.
            (media/'copy.avi').unlink()
            data['pairs']=[p for p in data['pairs'] if names['copy.avi'] not in (p['a'],p['b'])]
            stop.clear()
            result=run_stages(data,stop,lambda s:None,lambda d,f:None,cache,['1','2'],False)
            self.assertEqual(result,'done');self.assertEqual(pair('full.avi','small.avi')['kind'],'Video-Stichprobe 2')
            self.assertIsNone(pair('full.avi','trim.avi'));self.assertIsNone(pair('full.avi','other.avi'))
            self.assertEqual(run_stages(data,stop,lambda s:None,lambda d,f:None,cache,['1','2','3a','3b'],False),'done')
            self.assertEqual(pair('full.avi','trim.avi')['kind'],'Video-Kürzung 3b')
            self.assertAlmostEqual(max(pair('full.avi','trim.avi')['offset_a'],pair('full.avi','trim.avi')['offset_b']),5,delta=.5)
            self.assertIsNone(pair('full.avi','excerpt.avi'))
            self.assertEqual(run_stages(data,stop,lambda s:None,lambda d,f:None,cache,['1','2','3a','3b','4'],False),'done')
            self.assertEqual(pair('full.avi','excerpt.avi')['kind'],'Video-Teilinhalte')
            self.assertTrue(all(names['copy.avi'] not in (p['a'],p['b']) for p in data['pairs']))
            with self.assertRaises(ValueError):deletion_plan(data,{names['full.avi'],names['small.avi']},False)
    def test_dense_resume(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'full.avi';make(p,fake_frames());stop=threading.Event();saved=[]
            def interrupt(event):
                if len(saved)==0 and getattr(interrupt,'calls',0)>35:raise Cancelled()
                interrupt.calls=getattr(interrupt,'calls',0)+1
            with self.assertRaises(Cancelled):
                sample_video(str(p),stop,signature,interrupt,save_partial=lambda seq:saved.extend(seq))
            self.assertGreater(len(saved),0)
            r=sample_video(str(p),stop,signature,check,resume=saved)
            full=sample_video(str(p),stop,signature,check)
            self.assertEqual(r,full)

if __name__=='__main__':unittest.main()

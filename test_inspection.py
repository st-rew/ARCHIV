import os,tempfile,unittest,tkinter as tk
from pathlib import Path
from PIL import Image
from inspection import show_comparison, reveal_file

class InspectionTest(unittest.TestCase):
    def test_comparison(self):
        with tempfile.TemporaryDirectory() as d:
            paths=[Path(d)/'Bild A ä.png',Path(d)/'Bild B ü.png']
            for i,p in enumerate(paths):Image.new('RGB',(1400-i*300,900),(20,50,80+i)).save(p)
            entries=[dict(path=str(p),kind='Foto',size=p.stat().st_size) for p in paths]
            root=tk.Tk();root.geometry('640x420');root.update();calls=[]
            try:
                win=show_comparison(root,entries,dict(a=0,b=1,offset_a=0,offset_b=0),calls.append);root.update()
                for i,pane in enumerate(win.panes):
                    self.assertIsNotNone(pane.photo);self.assertEqual(pane.source.size,(1400-i*300,900))
                    self.assertLessEqual(pane.photo.width(),pane.canvas.winfo_width())
                    pane.set_fit(False);root.update();self.assertEqual(pane.photo.width(),1400-i*300)
                    self.assertTrue(pane.canvas.winfo_ismapped())
                    for child in pane.winfo_children():
                        for b in child.winfo_children():
                            if b.winfo_class()=='TButton' and b.cget('text')=='Im Explorer zeigen':b.invoke()
                self.assertEqual(calls,[str(p) for p in paths]);win.destroy();root.update()
                with self.assertRaises(OSError):reveal_file(str(Path(d)/'fehlt.png'))
            finally:root.destroy()
if __name__=='__main__':unittest.main()

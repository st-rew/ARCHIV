import tempfile,unittest,tkinter as tk
from pathlib import Path
from PIL import Image
from group_preview import Gallery,show_group
class GalleryTest(unittest.TestCase):
    def test_five_visible(self):
        with tempfile.TemporaryDirectory() as d:
            entries=[]
            for i in range(5):
                p=Path(d)/f'{i}.png';Image.new('RGB',(800+i,600),(20*i,80,90)).save(p)
                entries.append(dict(path=str(p),kind='Foto',w=800+i,h=600,duration=0,size=p.stat().st_size))
            root=tk.Tk();root.geometry('900x540');root.update()
            try:
                calls=[];strip=Gallery(root,True,calls.append);strip.pack(fill='x');strip.set_group(entries,range(5),{},0)
                root.update()
                self.assertEqual(list(strip.visible_indices()),list(range(5)))
                for i in range(5):
                    strip.load_next(i)
                root.update();self.assertEqual(len(strip.cache),5)
                strip.canvas.event_generate('<Button-1>',x=2*strip.tw+20,y=30);root.update()
                self.assertEqual(calls[-1],2)
                win=show_group(root,entries,list(range(5)),{},0,lambda i:dict(a=0,b=i or 1,offset_a=0,offset_b=0),lambda p:None);root.update()
                self.assertEqual(win.gallery.ids,list(range(5)))
                for i in range(5):win.gallery.load_next(i)
                root.update();self.assertEqual(len(win.gallery.cache),5)
                win.destroy();root.update()
            finally:root.destroy()
if __name__=='__main__':unittest.main()

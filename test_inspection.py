import os,tempfile,unittest,tkinter as tk
from pathlib import Path
from tkinter import ttk
from PIL import Image
from inspection import show_comparison, reveal_file, bind_tree_inspection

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
    def test_double_click_does_not_consume_modified_click(self):
        root=tk.Tk();root.geometry('700x400');calls=[]
        try:
            tree=ttk.Treeview(root,columns=('a','b','filea','fileb'),show='headings',height=4)
            for k in ('a','b','filea','fileb'):tree.column(k,width=100)
            tree.pack(fill='both',expand=True)
            for i in range(10):tree.insert('','end',iid=str(i),values=('','','A','B'))
            root.update()
            bind_tree_inspection(tree,lambda e:calls.append(('normal',e.state & 5)) or 'break',lambda:calls.append(('inspect',0)))
            x,y,w,h=tree.bbox('0','filea');x+=w//2;y+=h//2
            def click(t,state):
                tree.event_generate('<ButtonPress-1>',x=x,y=y,time=t,state=state)
                tree.event_generate('<ButtonRelease-1>',x=x,y=y,time=t+1,state=state);root.update()
            click(1000,0);click(1050,1)
            self.assertEqual(calls,[('normal',0),('normal',1)])
            click(2000,0);click(2050,0)
            self.assertEqual(calls[-3:],[('normal',0),('normal',0),('inspect',0)])
        finally:root.destroy()
if __name__=='__main__':unittest.main()

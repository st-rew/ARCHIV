import tempfile,unittest,tkinter as tk,time
from pathlib import Path
from PIL import Image
from inline_table import InlineTable
from inspection import bind_tree_inspection

class InlineTest(unittest.TestCase):
    def test_group_order_scroll_and_click(self):
        with tempfile.TemporaryDirectory() as d:
            root=tk.Tk();root.geometry('750x300')
            entries=[]
            for i in range(7):
                p=Path(d)/f'{i}.png';Image.new('RGB',(800+i,600),(20*i,80,90)).save(p)
                entries.append(dict(path=str(p),kind='Foto',w=800+i,h=600,duration=0,size=p.stat().st_size))
            table=InlineTable(root,columns=('mark','group','left','kind'))
            table.pack(fill='both',expand=True)
            calls=[]
            def click(e):
                if table.identify_region(e.x,e.y)=='thumbnail':
                    calls.append(table.thumbnail_at(e.x,e.y))
                return 'break'
            bind_tree_inspection(table,click,lambda:calls.append('open'))
            try:
                for i in range(7):
                    table.insert('','end',iid=str(i),values=('☐',f'{1 if i<2 else 2} · B{i}',f'{i}.png','Exakt'))
                table.set_media(entries,{str(i):0 if i<2 else 1 for i in range(7)},{})
                root.update()
                blocks=[(kind,ids) for kind,ids,_,_ in table._blocks if kind!='gap']
                self.assertEqual(blocks,[('row',('0',)),('row',('1',)),('tiles',('0','1')),('row',('2',)),('row',('3',)),('row',('4',)),('row',('5',)),('row',('6',)),('tiles',('2','3','4','5','6'))])
                self.assertEqual(table.get_children(),tuple(map(str,range(7))))
                end=time.monotonic()+5
                while (table._generation,0) not in table._cache and time.monotonic()<end:
                    root.update();time.sleep(.02)
                self.assertIn((table._generation,0),table._cache)
                self.assertNotIn((table._generation,6),table._cache)
                y=next(y for k,ids,y,h in table._blocks if k=='tiles')+30-int(table.canvasy(0))
                table.event_generate('<ButtonPress-1>',x=20,y=y,time=1000);table.event_generate('<ButtonRelease-1>',x=20,y=y,time=1001)
                root.update()
                self.assertEqual(calls,['0'])
                self.assertTrue(all(table.set(str(i),'mark')=='☐' for i in range(7)))
                table.event_generate('<ButtonPress-1>',x=20,y=y,time=1050);table.event_generate('<ButtonRelease-1>',x=20,y=y,time=1051)
                root.update();self.assertEqual(calls,['0','0','open'])
                table.set('1','mark','☑');table.yview('moveto',1);root.update()
                self.assertEqual(table.set('1','mark'),'☑')
                end=time.monotonic()+5
                while (table._generation,6) not in table._cache and time.monotonic()<end:
                    root.update();time.sleep(.02)
                self.assertIn((table._generation,6),table._cache)
                root.geometry('350x300');root.update()
                tile_rows=[ids for k,ids,_,_ in table._blocks if k=='tiles']
                self.assertEqual(tile_rows,[('0','1'),('2','3'),('4','5'),('6',)])
                table.set_previews(False);root.update()
                self.assertFalse(any(k=='tiles' for k,_,_,_ in table._blocks))
                self.assertEqual(table.set('1','mark'),'☑')
                table.detach('0');table.detach('1');root.update()
                self.assertEqual(table.get_children(),('2','3','4','5','6'))
                table.move('0','','end');table.move('1','','end');root.update()
                self.assertEqual(table.set('1','mark'),'☑')
            finally:root.destroy()

if __name__=='__main__':unittest.main()

"""Scrollable group previews; decode only tiles that are actually visible."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from collections import OrderedDict
from PIL import Image,ImageTk
from inspection import read_image,show_comparison

class Gallery(ttk.Frame):
    def __init__(self,parent,horizontal=False,on_select=None,on_open=None):
        super().__init__(parent)
        self.horizontal=horizontal;self.on_select=on_select;self.on_open=on_open
        self.tw=140 if horizontal else 250
        self.th=102 if horizontal else 208
        self.canvas=tk.Canvas(self,highlightthickness=0,background='#e8ebee',height=self.th)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.rowconfigure(0,weight=1);self.columnconfigure(0,weight=1)
        self.scroll=ttk.Scrollbar(self,orient='horizontal' if horizontal else 'vertical',command=self.scroll_to)
        self.scroll.grid(row=1,column=0,sticky='ew') if horizontal else self.scroll.grid(row=0,column=1,sticky='ns')
        if horizontal:self.canvas.configure(xscrollcommand=self.scroll.set)
        else:self.canvas.configure(yscrollcommand=self.scroll.set)
        self.ids=[];self.entries=[];self.offsets={};self.selected=None;self.cache=OrderedDict()
        self.pending=None;self.redraw_job=None;self.cols=1;self.failed=set()
        self.canvas.bind('<Configure>',lambda e:self.schedule())
        self.canvas.bind('<MouseWheel>',self.wheel)
        self.canvas.bind('<Button-4>',lambda e:self.wheel(e,1))
        self.canvas.bind('<Button-5>',lambda e:self.wheel(e,-1))
        self.canvas.bind('<Button-1>',self.click)
        self.canvas.bind('<Double-Button-1>',self.double)
        self.bind('<Destroy>',self.cleanup,add='+')

    def cleanup(self,event=None):
        if event is not None and event.widget is not self:return
        for job in (self.pending,self.redraw_job):
            if job is not None:
                try:self.after_cancel(job)
                except tk.TclError:pass
        self.pending=None;self.redraw_job=None;self.cache.clear()

    def clear(self):
        self.set_group([],[],{},None)

    def set_group(self,entries,ids,offsets,selected):
        ids=list(ids)
        if self.entries is not entries or ids!=self.ids or offsets!=self.offsets:
            self.cleanup()
            self.entries=entries;self.ids=ids;self.offsets=dict(offsets);self.failed=set()
            self.canvas.xview_moveto(0);self.canvas.yview_moveto(0)
        self.selected=selected;self.schedule()

    def scroll_to(self,*args):
        if self.horizontal:self.canvas.xview(*args)
        else:self.canvas.yview(*args)
        self.schedule()

    def wheel(self,e,direction=None):
        d=direction if direction is not None else (1 if e.delta>0 else -1)
        self.scroll_to('scroll',-d*3,'units');return 'break'

    def schedule(self):
        if self.redraw_job is None:self.redraw_job=self.after_idle(self.draw)

    def visible_indices(self):
        c=self.canvas
        if not self.ids:return []
        if self.horizontal:
            first=max(0,int(c.canvasx(0)//self.tw));last=min(len(self.ids),int(c.canvasx(c.winfo_width())//self.tw)+1)
        else:
            first=max(0,int(c.canvasy(0)//self.th)*self.cols)
            last=min(len(self.ids),(int(c.canvasy(c.winfo_height())//self.th)+1)*self.cols)
        return range(first,last)

    def draw(self):
        self.redraw_job=None
        c=self.canvas
        self.cols=max(1,len(self.ids)) if self.horizontal else max(1,c.winfo_width()//self.tw)
        nr=max(1,(len(self.ids)+self.cols-1)//self.cols)
        c.configure(scrollregion=(0,0,max(c.winfo_width(),self.cols*self.tw),max(c.winfo_height(),nr*self.th)))
        c.delete('all')
        wanted=[]
        if not self.ids:
            c.create_text(8,10,anchor='nw',text='Keine Gruppe ausgewählt');return
        for pos in self.visible_indices():
            i=self.ids[pos];x=(pos%self.cols)*self.tw;y=(pos//self.cols)*self.th
            e=self.entries[i];role='A' if pos==0 else f'B{pos}'
            active=i==self.selected
            c.create_rectangle(x+3,y+3,x+self.tw-3,y+self.th-3,fill='#ffffff',outline='#175fa8' if active else '#aab4bf',width=3 if active else 1)
            c.create_text(x+9,y+8,anchor='nw',text=f'{role} · {e["w"]}×{e["h"]}',font='TkDefaultFont',fill='#182c40')
            imh=58 if self.horizontal else 151
            if i in self.cache:
                self.cache.move_to_end(i)
                c.create_image(x+self.tw/2,y+25+imh/2,image=self.cache[i])
            else:
                c.create_text(x+self.tw/2,y+25+imh/2,text='Nicht lesbar' if i in self.failed else 'Vorschau …',fill='#59636d')
                if i not in self.failed:wanted.append(i)
            name=Path(e['path']).name
            max_chars=18 if self.horizontal else 33
            if len(name)>max_chars:name=name[:max_chars-1]+'…'
            c.create_text(x+self.tw/2,y+self.th-10,anchor='s',text=name)
        if wanted and self.pending is None:self.pending=self.after(5,self.load_next,wanted[0])

    def load_next(self,i):
        self.pending=None
        if i not in self.ids:return
        try:
            im=read_image(self.entries[i],self.offsets.get(i,0))
            im.thumbnail((self.tw-16,58 if self.horizontal else 151),Image.Resampling.LANCZOS)
            self.cache[i]=ImageTk.PhotoImage(im,master=self.canvas)
            while len(self.cache)>max(48,len(self.visible_indices())+8):self.cache.popitem(last=False)
        except Exception:self.failed.add(i)
        self.schedule()

    def index_at(self,event):
        x=self.canvas.canvasx(event.x);y=self.canvas.canvasy(event.y)
        if x<0 or y<0:return None
        col=int(x//self.tw);row=int(y//self.th)
        if col>=self.cols:return None
        pos=row*self.cols+col
        return self.ids[pos] if pos<len(self.ids) else None

    def click(self,event):
        i=self.index_at(event)
        if i is not None:
            self.selected=i;self.schedule()
            if self.on_select:self.on_select(i)

    def double(self,event):
        self.click(event)
        i=self.index_at(event)
        if i is not None and self.on_open:self.on_open(i)
        return 'break'

def show_group(parent,entries,ids,offsets,selected,pair_for,reveal):
    win=tk.Toplevel(parent);win.title(f'Gruppe vergleichen – {len(ids)} Dateien')
    win.geometry(f'{min(1150,parent.winfo_screenwidth()-60)}x{min(760,parent.winfo_screenheight()-100)}')
    win.minsize(580,340);win.columnconfigure(0,weight=1);win.rowconfigure(1,weight=1)
    ttk.Label(win,text=f'{len(ids)} Dateien · A = Vergleichsreferenz · Doppelklick für A/B in Originalgröße',padding=6).grid(row=0,column=0,sticky='ew')
    def open_pair(i):
        pair=pair_for(i)
        child=show_comparison(win,entries,pair,reveal);child.transient(win);child.grab_set()
        win.wait_window(child)
        if win.winfo_exists():win.grab_set()
    gallery=Gallery(win,on_open=open_pair);gallery.grid(row=1,column=0,sticky='nsew')
    gallery.set_group(entries,ids,offsets,selected)
    bar=ttk.Frame(win,padding=6);bar.grid(row=2,column=0,sticky='ew')
    ttk.Button(bar,text='A/B groß – Einpassen / 100 %',command=lambda:open_pair(gallery.selected if gallery.selected in ids else ids[1])).pack(side='left')
    ttk.Button(bar,text='Im Explorer zeigen',command=lambda:reveal(entries[gallery.selected]['path']) if gallery.selected in ids else None).pack(side='left',padx=5)
    ttk.Button(bar,text='Schließen',command=win.destroy).pack(side='right')
    win.gallery=gallery
    win.bind('<Escape>',lambda e:win.destroy())
    return win

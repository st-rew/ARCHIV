"""Scrollable result table with inline, lazily decoded group thumbnails."""
from collections import OrderedDict
from bisect import bisect_right
from pathlib import Path
import math
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image,ImageOps,ImageTk
from inspection import read_image


def thumbnail(entry,offset):
    if entry['kind']=='Foto':
        with Image.open(entry['path']) as raw:
            raw.draft('RGB',(240,180))
            im=ImageOps.exif_transpose(raw)
            im.thumbnail((112,82),Image.Resampling.LANCZOS)
            return im.convert('RGB')
    im=read_image(entry,offset)
    im.thumbnail((112,82),Image.Resampling.LANCZOS)
    return im


class InlineTable(tk.Canvas):
    """Treeview-compatible selection model, variable-height group layout.
    File IDs alone are selectable. Thumbnail strips are not additional rows.
    """
    tile_w=126
    tile_h=112
    head_h=26

    def __init__(self,parent,columns,**kw):
        super().__init__(parent,highlightthickness=0,background='#ffffff',takefocus=True,
                         width=600,height=120,**kw)
        self.columns=tuple(columns)
        self._widths={c:100 for c in columns}
        self._anchors={c:'w' for c in columns}
        self._headings={c:c for c in columns}
        self._rows={};self._order=OrderedDict();self._tags={}
        self._selection=set();self._focus=''
        self._entries=[];self._group_ids={};self._offsets={}
        self.previews=True
        self._dirty=True;self._blocks=[];self._starts=[];self._rects={}
        self._job=None;self._poll=None;self._pending=None;self._closed=False
        self._paused=False;self._thread=None
        self._results=queue.Queue();self._cache=OrderedDict();self._failed=set()
        self._generation=0;self._wanted=[]
        self._font=tkfont.nametofont('TkDefaultFont',root=self)
        self._headingfont=tkfont.nametofont('TkHeadingFont',root=self)
        self._rh=24;self._totalw=600;self._ncols=1
        self.bind('<Configure>',lambda e:self.refresh_layout(),add='+')
        self.bind('<MouseWheel>',self._wheel,add='+')
        self.bind('<Shift-MouseWheel>',lambda e:self._wheel(e,True),add='+')
        self.bind('<Button-4>',lambda e:self.yview('scroll',-3,'units'),add='+')
        self.bind('<Button-5>',lambda e:self.yview('scroll',3,'units'),add='+')
        for key,d in [('<Up>',-1),('<Down>',1),('<Prior>',-12),('<Next>',12)]:
            self.bind(key,lambda e,d=d:self._key_move(d),add='+')
        self.bind('<Home>',lambda e:self._key_move(-100000),add='+')
        self.bind('<End>',lambda e:self._key_move(100000),add='+')
        self.bind('<Destroy>',self._cleanup,add='+')
        super().configure(yscrollincrement=12,xscrollincrement=16)
    
    def configure(self,cnf=None,**kw):
        kw.pop('selectmode',None)
        return super().configure(cnf,**kw)
    config=configure

    def heading(self,col,text=None,**kw):
        if text is not None:self._headings[col]=text;self._schedule()

    def column(self,col,width=None,anchor=None,**kw):
        if width is not None:self._widths[col]=int(width)
        if anchor is not None:self._anchors[col]=anchor
        self.refresh_layout()

    def tag_configure(self,tag,**kw):
        self._tags[tag]=kw;self._schedule()

    def insert(self,parent,index,iid,values=(),tags=()):
        iid=str(iid);self._rows[iid]=dict(values=list(values),tags=tuple(tags))
        self._order[iid]=None;self.refresh_layout();return iid

    def exists(self,iid):return str(iid) in self._rows
    def get_children(self,item=None):return tuple(self._order)

    def delete(self,*items):
        for iid in items:
            self._rows.pop(str(iid),None);self._order.pop(str(iid),None)
            self._selection.discard(str(iid))
            if self._focus==str(iid):self._focus=''
        self.refresh_layout()

    def detach(self,iid):
        self._order.pop(iid,None);self._selection.discard(iid)
        self.refresh_layout()

    def move(self,iid,parent,index):
        if iid in self._rows:
            self._order[iid]=None;self._order.move_to_end(iid)
            self.refresh_layout()

    def item(self,iid,option=None,**kw):
        row=self._rows[iid]
        if 'tags' in kw:row['tags']=tuple(kw['tags']);self._schedule()
        if 'values' in kw:row['values']=list(kw['values']);self._schedule()
        return row[option] if option is not None else dict(row)

    def set(self,iid,column,value=None):
        row=self._rows[iid]['values'];i=self.columns.index(column)
        if value is None:return row[i]
        row[i]=value;self._schedule()

    def selection(self):
        return tuple(i for i in self._order if i in self._selection)

    def _ids(self,items):
        if isinstance(items,(tuple,list,set)):return {str(i) for i in items if str(i) in self._order}
        return {str(items)} if str(items) in self._order else set()

    def _select(self,ids):
        if ids!=self._selection:
            self._selection=ids;self._schedule()
            self.event_generate('<<TreeviewSelect>>',when='tail')

    def selection_set(self,items):self._select(self._ids(items))
    def selection_add(self,items):self._select(self._selection|self._ids(items))
    def selection_remove(self,items):self._select(self._selection-self._ids(items))
    def selection_toggle(self,items):self._select(self._selection^self._ids(items))
    def focus(self,iid=None):
        if iid is None:return self._focus
        if iid in self._rows:self._focus=iid;self._schedule()

    def _key_move(self,d):
        rows=self.get_children()
        if rows:
            i=rows.index(self._focus) if self._focus in rows else 0
            iid=rows[max(0,min(len(rows)-1,i+d))]
            self.focus(iid);self.selection_set(iid);self.see(iid)
        return 'break'

    def set_media(self,entries,group_ids,offsets):
        self._entries=entries
        self._group_ids=dict(group_ids);self._offsets=dict(offsets)
        self._generation+=1;self._cache.clear();self._failed.clear();self._paused=False
        self.refresh_layout()

    def set_previews(self,on):
        if self.previews!=bool(on):
            self.previews=bool(on);self.refresh_layout()

    def refresh_layout(self):
        self._dirty=True;self._schedule()

    def _layout(self):
        if not self._dirty:return
        self._dirty=False
        self._rh=max(22,self._font.metrics('linespace')+7)
        self.head_h=max(25,self._headingfont.metrics('linespace')+9)
        self._totalw=max(sum(self._widths.values()),self.winfo_width())
        self._ncols=max(1,(max(1,self.winfo_width())-8)//self.tile_w)
        self._blocks=[];self._starts=[];self._rects={}
        y=self.head_h;group=[]
        def block(kind,ids,h):
            nonlocal y
            self._starts.append(y);self._blocks.append((kind,ids,y,h));y+=h
        def flush():
            if self.previews and group:
                for start in range(0,len(group),self._ncols):
                    block('tiles',tuple(group[start:start+self._ncols]),self.tile_h)
                block('gap',(),5)
        previous=None
        for iid in self._order:
            gid=self._group_ids.get(iid)
            if group and gid!=previous:
                flush();group=[]
            self._rects[iid]=y
            block('row',(iid,),self._rh)
            group.append(iid);previous=gid
        flush()
        self._height=max(y,self.winfo_height())
        super().configure(scrollregion=(0,0,self._totalw,self._height))

    def yview(self,*args):
        if args:self._layout()
        r=super().yview(*args)
        if args:self._schedule()
        return r

    def xview(self,*args):
        r=super().xview(*args)
        if args:self._schedule()
        return r

    def _wheel(self,event,horizontal=False):
        delta=getattr(event,'delta',0)
        if delta:
            steps=-int(delta/120) if abs(delta)>=120 else (-1 if delta>0 else 1)
            (self.xview if horizontal else self.yview)('scroll',steps*5,'units')
        return 'break'

    def see(self,iid):
        self._layout()
        if iid not in self._rects:return
        y=self._rects[iid];top=self.canvasy(0);h=self.winfo_height()
        if y<top+self.head_h:
            super().yview_moveto(max(0,(y-self.head_h-12)/max(1,self._height)))
        elif y+self._rh>top+h:
            super().yview_moveto(min(1,(y+self._rh-h+12)/max(1,self._height)))
        self._schedule()

    def bbox(self,iid,column=None):
        self._layout()
        if iid not in self._rects:return ()
        y=self._rects[iid]-self.canvasy(0)
        if y<self.head_h or y+self._rh>self.winfo_height():return ()
        if column is None:return (int(-self.canvasx(0)),int(y),self._totalw,self._rh)
        x=sum(self._widths[c] for c in self.columns[:self.columns.index(column)])
        return (int(x-self.canvasx(0)),int(y),self._widths[column],self._rh)

    def _hit(self,x,y):
        self._layout()
        if y<self.head_h:return ('heading','')
        cy=self.canvasy(y);n=bisect_right(self._starts,cy)-1
        if n<0 or n>=len(self._blocks):return ('nothing','')
        kind,ids,top,h=self._blocks[n]
        if cy>=top+h:return ('nothing','')
        if kind=='row':return ('cell',ids[0])
        if kind=='tiles':
            col=int((x-4)//self.tile_w)
            if 0<=col<len(ids) and 4+col*self.tile_w<=x<=4+(col+1)*self.tile_w-5:
                return ('thumbnail',ids[col])
        return ('nothing','')

    def identify_region(self,x,y):return self._hit(x,y)[0]
    def identify_row(self,y):
        self._layout()
        if y<self.head_h:return ''
        n=bisect_right(self._starts,self.canvasy(y))-1
        if 0<=n<len(self._blocks):
            kind,ids,top,h=self._blocks[n]
            if kind=='row' and self.canvasy(y)<top+h:return ids[0]
        return ''
    def thumbnail_at(self,x,y):
        kind,iid=self._hit(x,y)
        return iid if kind=='thumbnail' else ''
    def identify_column(self,x):
        pos=self.canvasx(x);left=0
        for i,col in enumerate(self.columns,1):
            left+=self._widths[col]
            if pos<left:return '#'+str(i)
        return ''

    def _schedule(self):
        if not self._closed and self._job is None:
            self._job=self.after_idle(self._draw)

    def _shorten(self,s,width,font):
        s=str(s)
        if font.measure(s)<=width:return s
        lo,hi=0,len(s)
        while lo<hi:
            mid=(lo+hi+1)//2
            if font.measure(s[:mid]+'…')<=width:lo=mid
            else:hi=mid-1
        return s[:lo]+'…'

    def _row_color(self,iid):
        tags=self._rows[iid]['tags']
        style=self._tags.get(tags[0],{}) if tags else {}
        return style.get('background','#ffffff')

    def _draw(self):
        self._job=None
        if self._closed:return
        self._layout()
        super().delete('all')
        top=self.canvasy(0);left=self.canvasx(0);bottom=top+self.winfo_height()
        right=left+self.winfo_width()
        self._wanted=[]
        start=max(0,bisect_right(self._starts,top)-1)
        for kind,ids,y,h in self._blocks[start:]:
            if y>=bottom:break
            if y+h<top+self.head_h:continue
            if kind=='row':
                iid=ids[0];row=self._rows[iid];color=self._row_color(iid)
                self.create_rectangle(0,y,self._totalw,y+h,fill=color,outline='#c6cdd3')
                if iid in self._selection:
                    self.create_rectangle(1,y+1,self._totalw-1,y+h-1,outline='#2564a3',width=2)
                x=0
                for c,v in zip(self.columns,row['values']):
                    w=self._widths[c]
                    if x+w>=left and x<=right:
                        centered=self._anchors[c]=='center'
                        self.create_text(x+w/2 if centered else x+5,y+h/2,
                            text=self._shorten(v,w-8,self._font),
                            anchor='center' if centered else 'w',font=self._font,fill='#142331')
                    x+=w
            elif kind=='tiles':
                for col,iid in enumerate(ids):
                    i=int(iid);x=left+4+col*self.tile_w
                    if i>=len(self._entries):continue
                    row=self._rows[iid]['values'];bg=self._row_color(iid)
                    self.create_rectangle(x,y+3,x+self.tile_w-5,y+h-3,fill=bg,outline='#2564a3' if iid in self._selection else '#bcc4cc')
                    key=(self._generation,i)
                    photo=self._cache.get(key)
                    if photo is not None:
                        self._cache.move_to_end(key)
                        self.create_image(x+(self.tile_w-5)/2,y+46,image=photo)
                    else:
                        self.create_text(x+(self.tile_w-5)/2,y+46,text='Nicht lesbar' if key in self._failed else 'Vorschau …',font=self._font,fill='#5b6670')
                        if key not in self._failed:self._wanted.append(key)
                    role=str(row[1]).split(' · ')[-1].split(' ')[0]
                    label=role+(' · markiert' if row[0]=='☑' else ' · frei')
                    self.create_text(x+(self.tile_w-5)/2,y+97,text=self._shorten(label,self.tile_w-10,self._font),font=self._font,fill='#142331')
        # Fixed header, painted last so rows cannot cover it.
        self.create_rectangle(0,top,self._totalw,top+self.head_h,fill='#e8edf2',outline='#b9c3cf')
        x=0
        for c in self.columns:
            w=self._widths[c]
            if x+w>=left and x<=right:
                self.create_text(x+5,top+self.head_h/2,text=self._shorten(self._headings[c],w-8,self._headingfont),anchor='w',font=self._headingfont)
                self.create_line(x+w,top,x+w,top+self.head_h,fill='#b9c3cf')
            x+=w
        self._start_next()

    def pause_loading(self):
        self._paused=True
        t=self._thread
        if t is not None and t.is_alive():t.join(1.5)
        if t is not None and t.is_alive():
            self._paused=False;self._schedule();return False
        return True

    def _start_next(self):
        if self._closed or self._paused or self._pending is not None:return
        key=next((k for k in self._wanted if k not in self._cache and k not in self._failed and k[0]==self._generation),None)
        if key is None:return
        i=key[1];entry=dict(self._entries[i]);offset=self._offsets.get(i,0)
        self._pending=key
        results=self._results
        def work():
            try:im=thumbnail(entry,offset)
            except Exception:im=None
            results.put((key,im))
        self._thread=threading.Thread(target=work,daemon=True)
        self._thread.start()
        self._poll=self.after(30,self._receive)

    def _receive(self):
        self._poll=None
        if self._closed:return
        try:key,im=self._results.get_nowait()
        except queue.Empty:
            self._poll=self.after(30,self._receive);return
        self._pending=None
        if key[0]==self._generation:
            if im is None:self._failed.add(key)
            else:
                self._cache[key]=ImageTk.PhotoImage(im,master=self)
                # Keep visible thumbnails, plus a bounded scrolling cache.
                while len(self._cache)>max(160,len(self._wanted)+40):
                    self._cache.popitem(last=False)
        self._schedule()

    def _cleanup(self,event=None):
        if event is not None and event.widget is not self:return
        self._closed=True;self._paused=True
        if self._thread is not None and self._thread.is_alive():self._thread.join(.5)
        for job in (self._job,self._poll):
            if job is not None:
                try:self.after_cancel(job)
                except tk.TclError:pass
        self._cache.clear()

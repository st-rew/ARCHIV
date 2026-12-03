import os, sys, json, queue, threading, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont
from PIL import Image, ImageTk, ImageOps
import cv2
from engine import scan, Cancelled, deletion_plan, rename_media, unchanged, PHOTOS, VIDEOS
from recycle import recycle

BASE=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent
STATE=BASE/'Suchstand.json'
def size(n): return f'{n/1024/1024:.2f} MB'
def stamp(t): return f'{int(t)//60:02d}:{int(t)%60:02d}'
class Preview(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent,padding=6); self.cap=None; self.playing=False; self.after_id=None; self.entry=None; self.photo=None
        self.title=ttk.Label(self,wraplength=390); self.title.pack(fill='x')
        self.image=ttk.Label(self,anchor='center'); self.image.pack(fill='both',expand=True)
        self.pos=tk.DoubleVar(); self.slider=ttk.Scale(self,variable=self.pos,from_=0,to=1,command=self.seek); self.slider.pack(fill='x')
        bar=ttk.Frame(self); bar.pack(fill='x')
        ttk.Button(bar,text='▶ / Pause (stumm)',command=self.toggle).pack(side='left')
        self.note=ttk.Label(self); self.note.pack(fill='x')
    def clear(self):
        self.playing=False
        if self.after_id is not None:
            self.after_cancel(self.after_id); self.after_id=None
        if self.cap is not None: self.cap.release(); self.cap=None
        self.entry=None; self.image.configure(image='',text=''); self.title.configure(text=''); self.note.configure(text='')
    def show(self,e,offset):
        self.clear(); self.entry=e
        self.title.configure(text=f'{Path(e["path"]).name} | {size(e["size"])} | {e["w"]} × {e["h"]} | {stamp(e["duration"])}\n{e["path"]}')
        try:
            if e['kind']=='Foto':
                with Image.open(e['path']) as im: self.draw(ImageOps.exif_transpose(im).convert('RGB'))
            else:
                self.cap=cv2.VideoCapture(e['path'])
                if not self.cap.isOpened(): raise ValueError('Video nicht lesbar')
                self.slider.configure(to=max(1,e['duration'])); self.pos.set(offset); self.seek(offset)
        except Exception as err: self.image.configure(text=f'Vorschau nicht möglich: {err}')
    def draw(self,im):
        im.thumbnail((300,155)); self.photo=ImageTk.PhotoImage(im); self.image.configure(image=self.photo,text='')
    def frame(self):
        if self.cap is None: return False
        ok,fr=self.cap.read()
        if ok: self.draw(Image.fromarray(cv2.cvtColor(fr,cv2.COLOR_BGR2RGB)))
        return ok
    def seek(self,v):
        if self.cap is not None:
            self.cap.set(cv2.CAP_PROP_POS_MSEC,float(v)*1000); self.frame(); self.note.configure(text=stamp(float(v)))
    def toggle(self):
        if self.cap is None: return
        self.playing=not self.playing
        if self.playing and self.after_id is None: self.tick()
    def tick(self):
        self.after_id=None
        if not self.playing or self.cap is None: return
        if not self.frame(): self.playing=False; return
        t=self.cap.get(cv2.CAP_PROP_POS_MSEC)/1000; self.pos.set(t); self.note.configure(text=stamp(t))
        fps=self.cap.get(cv2.CAP_PROP_FPS)
        self.after_id=self.after(max(15,int(1000/(fps if fps>0 else 25))),self.tick)
    def external(self):
        if self.entry:
            try: os.startfile(self.entry['path'])
            except OSError as err: messagebox.showerror('Öffnen',str(err))
class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('MediaDuplicateFinder V1.3'); self.geometry('850x580'); self.minsize(440,300)
        self.roots=[]; self.data=None; self.marked=set(); self.current=None; self.busy=False; self.q=queue.Queue(); self.stop=threading.Event(); self.visual=tk.BooleanVar(value=True)
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.canvas=tk.Canvas(self,highlightthickness=0)
        self.body=ttk.Frame(self.canvas)
        self.body_id=self.canvas.create_window((0,0),window=self.body,anchor='nw')
        self.scroll=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.hscroll=ttk.Scrollbar(self,orient='horizontal',command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.scroll.set,xscrollcommand=self.hscroll.set)
        self.body.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.body_id,width=max(690,e.width)))
        self.bind_all('<MouseWheel>',self.wheel,add='+')
        self.bind('<Control-minus>',lambda e:self.zoom(-1))
        self.bind('<Control-plus>',lambda e:self.zoom(1))
        self.bind('<Control-KP_Subtract>',lambda e:self.zoom(-1))
        self.bind('<Control-KP_Add>',lambda e:self.zoom(1))
        top=ttk.Frame(self.body,padding=5); top.pack(fill='x')
        ttk.Label(top,text='Foto- und Video-Duplikate',font=('Segoe UI',18,'bold')).pack(anchor='w')
        self.folders=tk.Listbox(top,height=2,selectmode='extended'); self.folders.pack(fill='x',pady=4)
        bar=ttk.Frame(top); bar.pack(fill='x')
        for label,cmd in [('Ordner hinzufügen',self.add),('Ordner entfernen',self.remove),('Suche starten',self.start),('Abbrechen',self.cancel),('Suchstand laden',self.load)]:
            ttk.Button(bar,text=label,command=cmd).pack(side='left',padx=2)
        ttk.Checkbutton(top,text='Ähnliche Inhalte und Videoausschnitte',variable=self.visual).pack(anchor='w')
        self.status=ttk.Label(top,text='Bereit. Keine Datei wird automatisch gelöscht.'); self.status.pack(anchor='w',pady=4)
        self.progress=ttk.Progressbar(top,mode='indeterminate'); self.progress.pack(fill='x')
        # Always-visible controls come BEFORE the expanding results and previews.
        actions=ttk.Frame(self,padding=3); actions.pack(side='top',fill='x')
        self.deletebutton=tk.Button(actions,text='0 löschen → Papierkorb',command=self.delete,bg='#a52020',fg='white',activebackground='#7c1717',activeforeground='white',disabledforeground='#dedede',font='TkDefaultFont',padx=9,pady=4)
        self.deletebutton.grid(row=0,column=0,sticky='w')
        ttk.Button(actions,text='Suchstand laden',command=self.load).grid(row=0,column=1,sticky='w')
        ttk.Button(actions,text='Markierte ansehen',command=self.review).grid(row=1,column=0,sticky='w')
        ttk.Button(actions,text='Auswahl leeren',command=self.clear_marks).grid(row=1,column=1,sticky='w')
        self.summary=ttk.Label(self,padding=2); self.summary.pack(fill='x')
        pairbar=ttk.Frame(self,padding=(10,2)); pairbar.pack(fill='x')
        self.markvars=[tk.BooleanVar(),tk.BooleanVar()]
        self.markbuttons=[]; self.renamebuttons=[]
        for i,k in enumerate(('A','B')):
            b=ttk.Checkbutton(pairbar,text=f'Datei {k} löschen',variable=self.markvars[i],command=lambda j=i:self.mark(j))
            b.grid(row=i,column=0,sticky='w');self.markbuttons.append(b)
            r=ttk.Button(pairbar,text=f'{k} umbenennen',command=lambda j=i:self.rename(j));r.grid(row=i,column=1,sticky='w');self.renamebuttons.append(r)
        ttk.Button(pairbar,text='−',width=3,command=lambda:self.zoom(-1)).grid(row=0,column=2)
        ttk.Button(pairbar,text='+',width=3,command=lambda:self.zoom(1)).grid(row=1,column=2)
        self.hscroll.pack(side='bottom',fill='x');self.scroll.pack(side='right',fill='y');self.canvas.pack(fill='both',expand=True)
        ttk.Label(self.body,text='Klick in „Löschen A/B“ setzt oder entfernt das Häkchen. Klick auf den Dateinamen zeigt die Vorschau.',padding=(10,2)).pack(fill='x')
        result=ttk.Frame(self.body,padding=(5,0));self.result=result; result.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(result,columns=('mark_a','left','mark_b','right','kind','score'),show='headings',height=5,selectmode='browse')
        for c,title,w in [('mark_a','Löschen A',82),('left','Datei A',180),('mark_b','Löschen B',82),('right','Datei B',180),('kind','Trefferart',125),('score','Bildtreffer',75)]:
            self.tree.heading(c,text=title); self.tree.column(c,width=w,minwidth=w if c not in ('left','right') else 95,stretch=c in ('left','right'),anchor='center' if c in ('mark_a','mark_b','score') else 'w')
        scroll=ttk.Scrollbar(result,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y'); self.tree.pack(fill='both',expand=True); self.tree.bind('<<TreeviewSelect>>',self.select); self.tree.bind('<Button-1>',self.tree_click)
        self.detail=ttk.Label(self.body,text='Treffer anklicken, um beide Dateien zu prüfen.',padding=6); self.detail.pack(fill='x')
        previews=ttk.Frame(self.body); previews.pack(fill='both',expand=True)
        self.pv=[Preview(previews),Preview(previews)]
        for p in self.pv:p.pack(side='left',fill='both',expand=True)
        self.update_summary()
        self.after(100,self.poll)
    def wheel(self,event):
        if event.widget.winfo_toplevel()!=self:return
        if isinstance(event.widget,(ttk.Treeview,tk.Listbox)):return
        if event.delta:self.canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
    def zoom(self,d):
        for name in ('TkDefaultFont','TkTextFont','TkHeadingFont','TkMenuFont','TkFixedFont'):
            f=tkfont.nametofont(name);n=f.cget('size');f.configure(size=(1 if n>=0 else -1)*max(6,min(18,abs(n)+d)))
        self.update_idletasks()
        return 'break'
    def on_close(self):
        if self.busy:
            self.stop.set(); return
        for p in self.pv: p.clear()
        self.destroy()
    def add(self):
        if self.busy:return
        p=filedialog.askdirectory()
        if p and p not in self.roots:self.roots.append(p); self.folders.insert('end',p)
    def remove(self):
        if self.busy:return
        for i in reversed(self.folders.curselection()): self.roots.pop(i); self.folders.delete(i)
    def start(self):
        if self.busy or not self.roots:return
        self.loaded=False; self.stop.clear(); self.busy=True; self.progress.start(12); self.data=None; self.marked.clear(); self.fill()
        roots=list(self.roots); visual=self.visual.get()
        def work():
            try:self.q.put(('done',scan(roots,self.stop,lambda s:self.q.put(('status',s)),visual)))
            except Cancelled:self.q.put(('cancel','Suche abgebrochen'))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def cancel(self): self.stop.set()
    def poll(self):
        try:
            for _ in range(100):
                typ,value=self.q.get_nowait()
                if typ=='status': self.status.configure(text=value)
                elif typ=='done':
                    self.busy=False;self.progress.stop();self.data=value;self.fill();self.save()
                    self.status.configure(text=f'{len(value["entries"])} Medien, {len(value["pairs"])} Treffer, {len(value["errors"])} Hinweise.')
                    if value['errors']: self.status.configure(text=self.status.cget('text')+' Details im Suchstand.json.')
                else:
                    self.busy=False; self.progress.stop(); self.status.configure(text=value)
                    if typ=='error':messagebox.showerror('Fehler',value)
        except queue.Empty:pass
        self.after(100,self.poll)
    def save(self):
        if self.data is None:return
        try:
            tmp=STATE.with_suffix('.tmp');tmp.write_text(json.dumps(self.data,ensure_ascii=False),encoding='utf-8');tmp.replace(STATE)
        except OSError as e:self.status.configure(text=f'Suchstand nicht gespeichert: {e}')
    def load(self,path=None):
        if self.busy:return
        if path is None:path=STATE if STATE.exists() else filedialog.askopenfilename(title='Suchstand auswählen',filetypes=[('Suchstand','*.json')])
        if not path:return
        try:
            d=json.loads(Path(path).read_text(encoding='utf-8'))
            valid={i for i,e in enumerate(d['entries']) if Path(e['path']).is_absolute() and Path(e['path']).suffix.lower() in PHOTOS|VIDEOS and e['kind'] in ('Foto','Video') and unchanged(e)}
            d['pairs']=[p for p in d['pairs'] if type(p['a']) is int and type(p['b']) is int and p['a']!=p['b'] and p['a'] in valid and p['b'] in valid and p['kind'] in ('Exakt','Ähnliches Foto','Ähnliches Video','Video-Teilinhalte')]
            self.data=d;self.loaded=False;self.marked.clear();self.fill();self.status.configure(text=f'Suchstand geladen: {len(d["pairs"])} unveränderte Treffer.');self.save()
        except Exception as e:messagebox.showerror('Suchstand',str(e))
    def fill(self):
        self.tree.delete(*self.tree.get_children());self.current=None
        self.detail.configure(text='Treffer anklicken, um beide Dateien zu prüfen.')
        for p in self.pv:p.clear()
        if self.data:
            for k,p in enumerate(self.data['pairs']):
                a,b=(self.data['entries'][p[x]] for x in ('a','b'))
                if not os.path.exists(a['path']) or not os.path.exists(b['path']):continue
                self.tree.insert('', 'end',iid=str(k),values=('☐',Path(a['path']).name,'☐',Path(b['path']).name,p['kind'],'–' if p['score'] is None else str(p['score'])+' %'))
        self.update_summary()
        rows=self.tree.get_children()
        if rows:
            self.tree.selection_set(rows[0]);self.tree.focus(rows[0]);self.select()
    def tree_click(self,event):
        if self.busy or self.tree.identify_region(event.x,event.y)!='cell':return
        iid=self.tree.identify_row(event.y); col=self.tree.identify_column(event.x)
        if iid and col in ('#1','#3'):
            self.tree.selection_set(iid);self.tree.focus(iid);self.select();self.mark(0 if col=='#1' else 1)
            return 'break'
    def select(self,event=None):
        sel=self.tree.selection()
        if not sel or not self.data:
            self.current=None;self.update_summary();return
        candidate=self.data['pairs'][int(sel[0])]
        if self.current is candidate and all(pv.entry is not None for pv in self.pv):
            self.update_summary();return
        self.current=candidate
        p=self.current
        for pv,k in zip(self.pv,('a','b')):pv.show(self.data['entries'][p[k]],p['offset_'+k])
        self.detail.configure(text=f'{p["kind"]} | Start A {stamp(p["offset_a"])} / B {stamp(p["offset_b"])} | Vergleichsfenster {stamp(p["span"])}. Ähnliche Treffer immer selbst prüfen.')
        self.update_summary()
    def mark(self,k):
        if self.busy or self.current is None:return
        if getattr(self,'loaded',False):
            messagebox.showwarning('Suchstand','Gespeicherte Treffer sind nur zur Ansicht. Bitte erneut suchen.');self.update_summary();return
        i=self.current[('a','b')[k]]
        if i in self.marked:self.marked.remove(i)
        else:self.marked.add(i)
        self.update_summary()
    def rename(self,k,new_stem=None):
        if self.busy or self.current is None or not self.data:return
        if getattr(self,'loaded',False):
            messagebox.showwarning('Suchstand','Bitte vor dem Umbenennen erneut suchen.');return
        idx=self.current[('a','b')[k]]
        entry=self.data['entries'][idx]
        old=Path(entry['path'])
        if new_stem is None:
            hint='\nDiese Datei ist derzeit zum Löschen markiert. Die Markierung bleibt bestehen.' if idx in self.marked else ''
            new_stem=simpledialog.askstring('Datei umbenennen',f'Neuer Name ohne Dateiendung ({old.suffix} bleibt erhalten):{hint}',initialvalue=old.stem,parent=self)
        if new_stem is None:return
        iid=self.tree.selection()[0] if self.tree.selection() else None
        for p in self.pv:p.clear()
        try:
            new_path=rename_media(entry,new_stem)
            self.status.configure(text=f'Umbenannt: {Path(new_path).name}. Löschmarkierungen unverändert.')
            self.save()
        except (ValueError,OSError) as e:
            messagebox.showerror('Umbenennen',str(e),parent=self)
        finally:
            self.fill()
            if iid and self.tree.exists(iid):
                self.tree.selection_set(iid);self.tree.focus(iid);self.select()
    def clear_marks(self):
        self.marked.clear();self.update_summary()
    def update_summary(self):
        total=sum(self.data['entries'][i]['size'] for i in self.marked) if self.data else 0
        n=len(self.marked)
        self.summary.configure(text=f'{n} markiert | {size(total)} mögliche Freigabe. Eine Bestätigung für alle.')
        self.deletebutton.configure(text=f'{n} löschen → Papierkorb',state='normal' if n and not self.busy and not getattr(self,'loaded',False) else 'disabled')
        enabled=self.current is not None and not self.busy and not getattr(self,'loaded',False)
        for i,k in enumerate(('a','b')):
            self.markvars[i].set(bool(self.current and self.current[k] in self.marked))
            self.markbuttons[i].configure(state='normal' if enabled else 'disabled')
            self.renamebuttons[i].configure(state='normal' if enabled else 'disabled')
        if self.data:
            for iid in self.tree.get_children():
                p=self.data['pairs'][int(iid)]
                for k in ('a','b'):self.tree.set(iid,'mark_'+k,'☑' if p[k] in self.marked else '☐')
    def review(self):
        if not self.marked:return
        win=tk.Toplevel(self);win.title('Markierte Dateien');win.geometry('850x400')
        box=tk.Listbox(win,selectmode='extended');box.pack(fill='both',expand=True)
        ids=sorted(self.marked)
        for i in ids:box.insert('end',self.data['entries'][i]['path'])
        def unmark():
            for n in box.curselection():self.marked.discard(ids[n])
            self.update_summary();win.destroy()
        ttk.Button(win,text='Ausgewählte abwählen',command=unmark).pack()
    def delete(self):
        if self.busy or not self.marked or not self.data:return
        if getattr(self,'loaded',False):messagebox.showwarning('Suchstand','Bitte erneut suchen.');return
        if not messagebox.askyesno('Papierkorb',f'{len(self.marked)} markierte Dateien in den Windows-Papierkorb verschieben?\nÄhnliche Videos können unterschiedliche Tonspuren enthalten.'):return
        for p in self.pv:p.clear()
        try:
            paths=deletion_plan(self.data,self.marked);recycle(paths)
            messagebox.showinfo('Papierkorb',f'{len(paths)} Dateien verschoben.')
        except Exception as e:messagebox.showerror('Papierkorb',str(e))
        finally:
            self.marked={i for i in self.marked if os.path.exists(self.data['entries'][i]['path'])}
            self.fill();self.save()
def main():
    if '--smoke-test' in sys.argv:
        import tempfile, shutil
        with tempfile.TemporaryDirectory() as d:
            first=Path(d)/'Original.png'; other=Path(d)/'Kopie.png'
            Image.new('RGB',(100,80),(100,140,200)).save(first); shutil.copyfile(first,other)
            a=App()
            try:
                a.save=lambda:None  # Do not write synthetic test results into the distributed folder.
                a.data=scan([d],threading.Event()); a.fill(); a.update()
                assert len(a.tree.get_children())==1
                a.tree.selection_set(a.tree.get_children()[0]);a.select();a.update()
                assert all(p.photo is not None for p in a.pv)
                a.markbuttons[1].invoke(); assert len(a.marked)==1
                assert a.tree.set(a.tree.get_children()[0],'mark_b')=='☑'
                a.markbuttons[0].invoke(); assert len(a.marked)==2
                a.clear_marks(); assert not a.marked
                a.geometry('800x500');a.update()
                for widget in [a.deletebutton,*a.markbuttons,*a.renamebuttons]:
                    assert widget.winfo_ismapped() and widget.winfo_rooty()+widget.winfo_height()<=a.winfo_rooty()+a.winfo_height(), 'Action outside window'
                a.zoom(-1);a.zoom(1);a.update()
                assert a.canvas.yview()[1]-a.canvas.yview()[0]<1
                a.canvas.yview_moveto(1);a.update();assert a.canvas.yview()[1]>.99
                a.canvas.yview_moveto(0);a.update()
                row=a.tree.get_children()[0]; a.tree.see(row);a.update()
                x,y,w,h=a.tree.bbox(row,'mark_a');a.tree.event_generate('<Button-1>',x=x+w//2,y=y+h//2);a.update()
                assert len(a.marked)==1 and a.tree.set(row,'mark_a')=='☑'
                a.clear_marks()
                a.rename(0,'Neu benannt'); assert not a.marked
                renamed=Path(a.data['entries'][a.current['a']]['path'])
                assert renamed.name=='Neu benannt.png' and renamed.exists()
                assert len(a.tree.get_children())==1
                a.mark(0); a.rename(0,'Noch ein Name'); assert len(a.marked)==1
                assert Path(a.data['entries'][a.current['a']]['path']).name=='Noch ein Name.png'
                a.clear_marks()
            finally:
                for p in a.pv:p.clear()
                a.destroy()
        return
    if '--recycle-smoke-test' in sys.argv:
        import tempfile, shutil, uuid
        import pythoncom
        from win32com.client import Dispatch
        token='MDF-CI-'+uuid.uuid4().hex
        with tempfile.TemporaryDirectory() as d:
            first=Path(d)/'survivor.png'; other=Path(d)/(token+'.png')
            Image.new('RGB',(100,80),(30,70,120)).save(first);shutil.copyfile(first,other)
            data=scan([d],threading.Event(),visual=False)
            selected={i for i,e in enumerate(data['entries']) if e['path']==str(other)}
            assert len(selected)==1
            plan=deletion_plan(data,selected)
            assert plan==[str(other)]
            pythoncom.CoInitialize()
            try:
                shellapp=Dispatch('Shell.Application')
                assert shellapp.NameSpace(10) is not None,'Recycle bin shell namespace unavailable'
                recycle(plan)
                assert first.exists() and not other.exists(),'Unexpected file state'
                for _ in range(25):
                    items=shellapp.NameSpace(10).Items()
                    if any(token in str(item.Name) for item in items):break
                    time.sleep(.2)
                else: raise AssertionError('Test file not found in actual Windows Recycle Bin')
            finally:pythoncom.CoUninitialize()
        # Exercise the actual visible delete button, not only the backend.
        with tempfile.TemporaryDirectory() as d:
            first=Path(d)/'Original.png'; other=Path(d)/(token+'-GUI.png'); third=Path(d)/(token+'-GUI2.png')
            Image.new('RGB',(100,80),(30,70,120)).save(first);shutil.copyfile(first,other);shutil.copyfile(first,third)
            a=App(); a.save=lambda:None
            original_ask,original_info,original_error=messagebox.askyesno,messagebox.showinfo,messagebox.showerror
            errors=[];confirmations=[]
            try:
                messagebox.askyesno=lambda *args,**kw: confirmations.append(args) or True
                messagebox.showinfo=lambda *args,**kw:None
                messagebox.showerror=lambda *args,**kw:errors.append(args)
                saved=Path(d)/'Suchstand.json';saved.write_text(json.dumps(scan([d],threading.Event())),encoding='utf-8')
                a.load(saved);a.update();assert not a.loaded and len(a.tree.get_children())==3
                for iid in a.tree.get_children():
                    p=a.data['pairs'][int(iid)]
                    for i,k in enumerate(('a','b')):
                        if Path(a.data['entries'][p[k]]['path']) in (other,third) and p[k] not in a.marked:
                            a.tree.selection_set(iid);a.select();a.markbuttons[i].invoke()
                assert len(a.marked)==2
                a.deletebutton.invoke();a.update()
                assert not errors,errors
                assert len(confirmations)==1 and first.exists() and not other.exists() and not third.exists()
                assert not a.marked and not a.tree.get_children()
            finally:
                messagebox.askyesno,messagebox.showinfo,messagebox.showerror=original_ask,original_info,original_error
                for p in a.pv:p.clear()
                a.destroy()
        return
    App().mainloop()
if __name__=='__main__':main()

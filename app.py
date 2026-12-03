import os, sys, json, queue, threading, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk, ImageOps
import cv2
from engine import scan, Cancelled, deletion_plan, rename_media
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
        ttk.Button(bar,text='Extern öffnen',command=self.external).pack(side='left')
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
        im.thumbnail((400,240)); self.photo=ImageTk.PhotoImage(im); self.image.configure(image=self.photo,text='')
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
        super().__init__(); self.title('MediaDuplicateFinder – Vorschauversion'); self.geometry('1200x850'); self.minsize(940,690)
        self.roots=[]; self.data=None; self.marked=set(); self.current=None; self.busy=False; self.q=queue.Queue(); self.stop=threading.Event(); self.visual=tk.BooleanVar(value=True)
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        top=ttk.Frame(self,padding=10); top.pack(fill='x')
        ttk.Label(top,text='Foto- und Video-Duplikate',font=('Segoe UI',18,'bold')).pack(anchor='w')
        self.folders=tk.Listbox(top,height=3,selectmode='extended'); self.folders.pack(fill='x',pady=4)
        bar=ttk.Frame(top); bar.pack(fill='x')
        for label,cmd in [('Ordner hinzufügen',self.add),('Ordner entfernen',self.remove),('Suche starten',self.start),('Abbrechen',self.cancel),('Suchstand laden',self.load)]:
            ttk.Button(bar,text=label,command=cmd).pack(side='left',padx=2)
        ttk.Checkbutton(bar,text='Ähnliche Inhalte und Videoausschnitte',variable=self.visual).pack(side='left',padx=8)
        self.status=ttk.Label(top,text='Bereit. Keine Datei wird automatisch gelöscht.'); self.status.pack(anchor='w',pady=4)
        self.progress=ttk.Progressbar(top,mode='indeterminate'); self.progress.pack(fill='x')
        result=ttk.Frame(self,padding=(10,0)); result.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(result,columns=('kind','left','right','score','marked'),show='headings',height=9,selectmode='browse')
        for c,title,w in [('kind','Trefferart',145),('left','Datei A',260),('right','Datei B',260),('score','Bildtreffer',90),('marked','Markiert',85)]:
            self.tree.heading(c,text=title); self.tree.column(c,width=w,stretch=c in ('left','right'))
        scroll=ttk.Scrollbar(result,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y'); self.tree.pack(fill='both',expand=True); self.tree.bind('<<TreeviewSelect>>',self.select)
        self.detail=ttk.Label(self,text='Treffer anklicken, um beide Dateien zu prüfen.',padding=6); self.detail.pack(fill='x')
        previews=ttk.Frame(self); previews.pack(fill='both',expand=True)
        self.pv=[Preview(previews),Preview(previews)]
        for i,p in enumerate(self.pv):
            p.pack(side='left',fill='both',expand=True)
            ttk.Button(p,text=f'Datei {"AB"[i]} umbenennen',command=lambda k=i:self.rename(k)).pack(pady=4)
        buttons=ttk.Frame(self,padding=6); buttons.pack(fill='x')
        self.markbuttons=[]
        for n in ('A','B'):
            i=len(self.markbuttons); b=ttk.Button(buttons,text=f'{n} markieren / abwählen',command=lambda k=i:self.mark(k)); b.pack(side='left',padx=4); self.markbuttons.append(b)
        ttk.Button(buttons,text='Markierte ansehen',command=self.review).pack(side='left',padx=4)
        ttk.Button(buttons,text='Auswahl leeren',command=self.clear_marks).pack(side='left',padx=4)
        ttk.Button(buttons,text='Markierte → Papierkorb',command=self.delete).pack(side='right',padx=4)
        self.summary=ttk.Label(self,padding=8); self.summary.pack(fill='x'); self.update_summary()
        self.after(100,self.poll)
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
    def load(self):
        if self.busy:return
        try:
            d=json.loads(STATE.read_text(encoding='utf-8'))
            if not isinstance(d.get('entries'),list) or not isinstance(d.get('pairs'),list): raise ValueError('Ungültiger Suchstand')
            # Saved results are review-only. Re-scan before any deletion.
            self.data=d; self.loaded=True; self.marked.clear();self.fill();self.status.configure(text='Suchstand geladen (nur Ansicht). Vor Löschung erneut suchen.')
        except Exception as e:messagebox.showerror('Suchstand',str(e))
    def fill(self):
        self.tree.delete(*self.tree.get_children());self.current=None
        for p in self.pv:p.clear()
        if self.data:
            for k,p in enumerate(self.data['pairs']):
                a,b=(self.data['entries'][p[x]] for x in ('a','b'))
                if not os.path.exists(a['path']) or not os.path.exists(b['path']):continue
                self.tree.insert('', 'end',iid=str(k),values=(p['kind'],Path(a['path']).name,Path(b['path']).name,'–' if p['score'] is None else str(p['score'])+' %',''))
        self.update_summary()
    def select(self,event=None):
        sel=self.tree.selection()
        if not sel or not self.data:return
        self.current=self.data['pairs'][int(sel[0])]
        p=self.current
        for pv,k in zip(self.pv,('a','b')):pv.show(self.data['entries'][p[k]],p['offset_'+k])
        self.detail.configure(text=f'{p["kind"]} | Start A {stamp(p["offset_a"])} / B {stamp(p["offset_b"])} | Vergleichsfenster {stamp(p["span"])}. Ähnliche Treffer immer selbst prüfen.')
    def mark(self,k):
        if self.busy or self.current is None:return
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
        self.summary.configure(text=f'{len(self.marked)} markiert | {size(total)} mögliche Freigabe. Papierkorb erst nach Bestätigung.')
        if self.data:
            for iid in self.tree.get_children():
                p=self.data['pairs'][int(iid)]
                self.tree.set(iid,'marked',', '.join(k.upper() for k in ('a','b') if p[k] in self.marked))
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
        finally:self.marked.clear();self.fill();self.save()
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
                a.mark(1); assert len(a.marked)==1
                a.mark(0); assert len(a.marked)==2
                a.clear_marks(); assert not a.marked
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
        return
    App().mainloop()
if __name__=='__main__':main()

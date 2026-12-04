import os, sys, json, queue, threading, time, copy
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont
from PIL import Image, ImageTk, ImageOps
os.environ.setdefault('OPENCV_FFMPEG_THREADS','1')
import cv2
cv2.setNumThreads(1)
from selection import SelectionMixin
from engine import scan, collect_media, Cancelled, deletion_plan, DeletionBlocked, rename_media, unchanged, PHOTOS, VIDEOS
from recycle import recycle
from inspection import show_comparison, reveal_file, bind_tree_inspection
from group_preview import show_group
from inline_table import InlineTable
from grouping import compare
from staged_search import STAGES,LABELS,ALL_KINDS,init_data,prepare,run_stages

BASE=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent
STATE=BASE/'Suchstand.json'
def size(n): return f'{n/1024/1024:.2f} MB'
def stamp(t): return f'{int(t)//60:02d}:{int(t)%60:02d}'
class Preview(ttk.Frame):
    """Small, fixed-height thumbnail. No video player, no external playback."""
    def __init__(self,parent):
        super().__init__(parent,padding=2)
        self.entry=None; self.photo=None
        self.image=ttk.Label(self,anchor='center',width=18)
        self.image.pack(side='left',padx=4)
        self.title=ttk.Label(self,justify='left',anchor='w',wraplength=200)
        self.title.pack(side='left',fill='both',expand=True)
    def clear(self):
        self.entry=None;self.photo=None
        self.image.configure(image='',text='–');self.title.configure(text='')
    def show(self,e,offset):
        self.clear();self.entry=e
        self.title.configure(text=f'{Path(e["path"]).name[:45]}\n{size(e["size"])} | {e["w"]} × {e["h"]}\n{stamp(e["duration"])}' if e['kind']=='Video' else f'{Path(e["path"]).name[:45]}\n{size(e["size"])} | {e["w"]} × {e["h"]}')
        try:
            if e['kind']=='Foto':
                with Image.open(e['path']) as im:self.draw(ImageOps.exif_transpose(im).convert('RGB'))
            else:
                cap=cv2.VideoCapture(e['path'])
                try:
                    if not cap.isOpened():raise ValueError('Nicht lesbar')
                    cap.set(cv2.CAP_PROP_POS_MSEC,float(offset)*1000)
                    ok,fr=cap.read()
                    if not ok:raise ValueError('Kein Bild')
                    self.draw(Image.fromarray(cv2.cvtColor(fr,cv2.COLOR_BGR2RGB)))
                finally:cap.release()
        except Exception:self.image.configure(text='Keine Vorschau')
    def draw(self,im):
        im.thumbnail((112,64)); bg=Image.new('RGB',(112,64),'#e7e7e7')
        bg.paste(im,((112-im.width)//2,(64-im.height)//2))
        self.photo=ImageTk.PhotoImage(bg);self.image.configure(image=self.photo,text='')
class App(SelectionMixin,tk.Tk):
    def __init__(self):
        super().__init__();self.title('MediaDuplicateFinder V2.3');self.geometry('900x540');self.minsize(580,340)
        self.roots=[];self.data=None;self.marked=set();self.current=None;self.busy=False;self.q=queue.Queue();self.stop=threading.Event();self.visual=tk.BooleanVar(value=True)
        self.stagevars={k:tk.BooleanVar(value=k in ('1','2')) for k in STAGES}
        self.close_after_pause=False
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.columnconfigure(0,weight=1);self.rowconfigure(4,weight=1)
        # Only the result table can grow. Action rows have absolute priority.
        actions=ttk.Frame(self,padding=4);actions.grid(row=0,column=0,sticky='ew')
        self.deletebutton=tk.Button(actions,text='0 löschen → Papierkorb',command=self.delete,bg='#a52020',fg='white',activebackground='#7c1717',activeforeground='white',disabledforeground='#dedede',font='TkDefaultFont',padx=8,pady=4)
        self.deletebutton.grid(row=0,column=0,sticky='ew',padx=2)
        ttk.Button(actions,text='Markierte ansehen',command=self.review).grid(row=0,column=1,padx=2)
        ttk.Button(actions,text='Auswahl leeren',command=self.clear_marks).grid(row=0,column=2,padx=2)
        self.summary=ttk.Label(actions,text='',anchor='w');self.summary.grid(row=1,column=0,columnspan=3,sticky='ew',padx=2)
        actions.columnconfigure(0,weight=1)
        search=ttk.Frame(self,padding=(4,0));search.grid(row=1,column=0,sticky='ew')
        ttk.Button(search,text='Ordner…',command=self.folder_dialog).grid(row=0,column=0,padx=2)
        ttk.Button(search,text='Suche starten',command=self.start).grid(row=0,column=1,padx=2)
        self.pausebutton=ttk.Button(search,text='Pause',command=self.cancel,state='disabled');self.pausebutton.grid(row=0,column=2,padx=2)
        ttk.Button(search,text='Suchstand laden',command=self.load).grid(row=0,column=3,padx=2)
        self.resumebutton=ttk.Button(search,text='Fortsetzen',command=self.resume,state='disabled');self.resumebutton.grid(row=0,column=4,padx=2)
        self.foldertext=ttk.Label(search,text='0 Ordner',anchor='w');self.foldertext.grid(row=1,column=2,columnspan=3,padx=2,sticky='ew')
        ttk.Button(search,text='Suchstufen…',command=self.stage_dialog).grid(row=1,column=0,columnspan=2,sticky='ew',padx=2)
        search.columnconfigure(4,weight=1)
        self.status=ttk.Label(self,text='Ordner wählen oder vorhandenen Suchstand laden.',anchor='w',padding=(6,2));self.status.grid(row=2,column=0,sticky='ew')
        self.progress=ttk.Progressbar(search,mode='indeterminate',length=80);self.progress.grid(row=2,column=0,columnspan=5,sticky='ew')
        pairbar=ttk.Frame(self,padding=(4,2));pairbar.grid(row=3,column=0,sticky='ew')
        self.markvars=[tk.BooleanVar(),tk.BooleanVar()]
        self.markbuttons=[];self.renamebuttons=[];self.folderbuttons=[];self.singlebuttons=[]
        for i,k in enumerate(('A','B')):
            b=ttk.Checkbutton(pairbar,text=f'{k} markieren',variable=self.markvars[i],command=lambda j=i:self.mark(j))
            b.grid(row=i,column=0,sticky='w',padx=2);self.markbuttons.append(b)
            r=ttk.Button(pairbar,text=f'{k} umbenennen',command=lambda j=i:self.rename(j));r.grid(row=i,column=1,padx=2);self.renamebuttons.append(r)
            f=ttk.Button(pairbar,text=f'Ordner {k}',command=lambda j=i:self.open_folder(j));f.grid(row=i,column=2,padx=2);self.folderbuttons.append(f)
            q=ttk.Button(pairbar,text=f'{k} einzeln löschen',command=lambda j=i:self.delete_single(j));q.grid(row=i,column=3,padx=2);self.singlebuttons.append(q)
        self.showpreview=tk.BooleanVar(value=True)
        ttk.Checkbutton(pairbar,text='Vorschauen',variable=self.showpreview,command=self.preview_visibility).grid(row=0,column=4,padx=2,sticky='w')
        ttk.Button(pairbar,text='−',width=2,command=lambda:self.zoom(-1)).grid(row=1,column=4,sticky='w')
        ttk.Button(pairbar,text='+',width=2,command=lambda:self.zoom(1)).grid(row=1,column=4,sticky='e')
        result=ttk.Frame(self,padding=(4,0));result.grid(row=4,column=0,sticky='nsew');result.rowconfigure(0,weight=1);result.columnconfigure(0,weight=1)
        self.tree=InlineTable(result,columns=('mark','group','left','kind','size','dimensions','path'))
        for c,title,w in [('mark','Löschen',65),('group','Gruppe / A-B',100),('left','Dateiname',175),('kind','Treffer zu A',130),('size','Größe',80),('dimensions','Auflösung / Dauer',125),('path','Vollständiger Pfad',320)]:
            self.tree.heading(c,text=title);self.tree.column(c,width=w,minwidth=w,stretch=c=='left',anchor='center' if c in ('mark','group') else 'w')
        self.vscroll=ttk.Scrollbar(result,orient='vertical',command=self.tree.yview)
        self.hscroll=ttk.Scrollbar(result,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=self.vscroll.set,xscrollcommand=self.hscroll.set)
        self.tree.grid(row=0,column=0,sticky='nsew');self.vscroll.grid(row=0,column=1,sticky='ns');self.hscroll.grid(row=1,column=0,sticky='ew')
        self.tree.bind('<<TreeviewSelect>>',self.select);self.tree.bind('<Button-1>',self.tree_click)
        self.detail=ttk.Label(self,text='Eine Datei je Zeile. A ist die Vergleichsreferenz; B anklicken zum Vergleich.',padding=(6,2));self.detail.grid(row=5,column=0,sticky='ew')
        bind_tree_inspection(self.tree,self.tree_click,self.inspect)
        self.bind('<Configure>',self.resize)
        for key,d in [('<Control-minus>',-1),('<Control-plus>',1),('<Control-KP_Subtract>',-1),('<Control-KP_Add>',1)]:
            self.bind(key,lambda e,d=d:self.zoom(d))
        self.setup_selection(actions);self.update_summary();self.poll_job=self.after(100,self.poll)
    def resize(self,event):
        if event.widget is self:self.preview_visibility()
    def preview_visibility(self):
        if hasattr(self,'tree'):self.tree.set_previews(self.showpreview.get())
    def zoom(self,d):
        for name in ('TkDefaultFont','TkTextFont','TkHeadingFont','TkMenuFont','TkFixedFont'):
            f=tkfont.nametofont(name);n=f.cget('size');f.configure(size=(1 if n>=0 else -1)*max(6,min(18,abs(n)+d)))
        self.tree.refresh_layout();self.update_idletasks();return 'break'
    def folder_dialog(self):
        if self.busy:return
        win=tk.Toplevel(self);win.title('Suchordner');win.geometry('600x300');win.transient(self)
        self.folders=tk.Listbox(win,selectmode='extended');self.folders.pack(fill='both',expand=True,padx=6,pady=6)
        for p in self.roots:self.folders.insert('end',p)
        row=ttk.Frame(win);row.pack(fill='x',padx=6,pady=4)
        ttk.Button(row,text='Hinzufügen',command=self.add).pack(side='left')
        ttk.Button(row,text='Entfernen',command=self.remove).pack(side='left')
        ttk.Checkbutton(win,text='Ähnliche Fotos suchen',variable=self.visual).pack(anchor='w',padx=6)
        ttk.Button(row,text='Fertig',command=win.destroy).pack(side='right')
        win.grab_set()
    def stage_dialog(self):
        if self.busy:return
        win=tk.Toplevel(self);win.title('Suchstufen auswählen');win.geometry('520x350');win.transient(self)
        ttk.Label(win,text='Videos – gewünschte Stufen kombinieren',padding=8).pack(anchor='w')
        for k in STAGES:
            ttk.Checkbutton(win,text=f'{k} – {LABELS[k]}',variable=self.stagevars[k]).pack(anchor='w',padx=10,pady=4)
        ttk.Checkbutton(win,text='Ähnliche Fotos suchen',variable=self.visual).pack(anchor='w',padx=10,pady=6)
        done=self.data.get('search',{}).get('done',[]) if self.data else []
        ttk.Label(win,text='Abgeschlossen: '+(', '.join(done) if done else 'noch keine')+'\nFortsetzen ergänzt noch nicht abgeschlossene Stufen.',wraplength=470,padding=8).pack(anchor='w')
        ttk.Button(win,text='Fertig',command=win.destroy).pack(pady=5)
        win.grab_set()
    def options(self):
        return [k for k in STAGES if self.stagevars[k].get()]
    def search_buttons(self):
        self.pausebutton.configure(state='normal' if self.busy else 'disabled')
        self.resumebutton.configure(state='normal' if not self.busy and self.data is not None else 'disabled')
    def open_folder(self,k):
        if self.current is None or self.busy:return
        p=self.data['entries'][self.current[('a','b')[k]]]['path']
        self.reveal_path(p)
    def reveal_path(self,p):
        try:reveal_file(p)
        except OSError as e:messagebox.showerror('Datei im Explorer zeigen',str(e),parent=self)
    def inspect_pair(self):
        if self.busy or self.current is None:return
        win=show_comparison(self,self.data['entries'],self.current,self.reveal_path)
        win.transient(self);win.grab_set();win.focus_set()
        return win
    def inspect(self):
        if self.busy or self.current is None:return
        g=self.group_for_current()
        if not g:return
        ids=g['members'];a=ids[0]
        win=show_group(self,self.data['entries'],ids,self.group_offsets(g),self.current['b'],lambda i:compare(a,i if i!=a else ids[1],self.edges),self.reveal_path)
        win.transient(self);win.grab_set();win.focus_set()
        return win
    def delete_single(self,k):
        if self.current is None or self.busy:return
        i=self.current[('a','b')[k]]
        self.delete({i})
    def destroy(self):
        for job in (getattr(self,'poll_job',None),getattr(self,'preview_job',None)):
            if job is not None:
                try:self.after_cancel(job)
                except tk.TclError:pass
        super().destroy()
    def on_close(self):
        if self.busy:
            self.close_after_pause=True;self.cancel();return
        self.save();self.destroy()
    def add(self):
        if self.busy:return
        p=filedialog.askdirectory()
        if p and p not in self.roots:self.roots.append(p); self.folders.insert('end',p);self.foldertext.configure(text=f'{len(self.roots)} Ordner')
    def remove(self):
        if self.busy:return
        for i in reversed(self.folders.curselection()): self.roots.pop(i); self.folders.delete(i)
        self.foldertext.configure(text=f'{len(self.roots)} Ordner')
    def start(self):
        if self.busy or not self.roots:return
        if self.data and not messagebox.askyesno('Neue Suche','Neue Suche starten? Der bisherige Suchstand wird ersetzt. Zum Ergänzen oder Weiterarbeiten Fortsetzen verwenden.'):return
        self.loaded=False;self.data=None;self.checks.clear();self.blocked.clear();self.filtervar.set('Alle Gruppen');self.fill()
        self.launch(None)
    def resume(self):
        if self.busy or self.data is None:return
        self.launch(copy.deepcopy(self.data))
    def launch(self,data):
        self.stop.clear();self.busy=True;self.progress.start(12);self.search_buttons();self.update_summary()
        roots=list(self.roots);visual=self.visual.get();options=self.options()
        def work():
            current=data
            try:
                if current is None:
                    self.q.put(('status','Dateien erfassen…'))
                    entries,errors=collect_media(roots,self.stop)
                    current=init_data(entries,errors,roots,options,visual)
                prepare(current,roots,options,visual)
                def checkpoint(d,force):
                    self.q.put(('checkpoint',copy.deepcopy(d)))
                last=[0.0]
                def progress(msg):
                    now=time.monotonic()
                    if now-last[0]>=.15:
                        self.q.put(('status',msg));last[0]=now
                result=run_stages(current,self.stop,progress,checkpoint,BASE/'Analysecache',options,visual)
                self.q.put((result,current))
            except Cancelled:self.q.put(('paused',current))
            except Exception as e:self.q.put(('failure',(current,str(e))))
        threading.Thread(target=work,daemon=True).start()
    def cancel(self):
        if self.busy:
            self.stop.set();self.pausebutton.configure(state='disabled');self.status.configure(text='Pause angefordert – offene Dateien werden geschlossen…')
    def poll(self):
        try:
            for _ in range(100):
                typ,value=self.q.get_nowait()
                if typ=='status':
                    if not self.stop.is_set():self.status.configure(text=value)
                elif typ=='checkpoint':
                    self.data=value;self.save()
                elif typ in ('done','paused','failure'):
                    self.busy=False;self.progress.stop()
                    error=None
                    if typ=='failure':value,error=value
                    if value is not None:
                        self.data=value;self.fill();self.save()
                    else:self.update_summary()
                    self.search_buttons()
                    n=len(self.data['pairs']) if self.data else 0
                    if typ=='done':self.status.configure(text=f'Suchstufen abgeschlossen – {n} Treffer. Weitere Stufen über Fortsetzen.')
                    elif typ=='paused':self.status.configure(text=f'Pausiert – {n} Treffer. Aufräumen oder Fortsetzen.')
                    else:
                        self.status.configure(text='Suche unterbrochen: '+str(error))
                        messagebox.showerror('Fehler',str(error))
                    if self.close_after_pause:
                        self.destroy();return
        except queue.Empty:pass
        self.poll_job=self.after(100,self.poll)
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
            d['pairs']=[p for p in d['pairs'] if type(p['a']) is int and type(p['b']) is int and p['a']!=p['b'] and p['a'] in valid and p['b'] in valid and p['kind'] in ALL_KINDS]
            self.data=d;self.loaded=False;self.checks.clear();self.blocked.clear();self.filtervar.set('Alle Gruppen');self.fill();self.search_buttons()
            info=d.get('search',{})
            if info.get('version')==1:
                self.roots=info.get('roots',[]);self.foldertext.configure(text=f'{len(self.roots)} Ordner')
                for k,v in self.stagevars.items():v.set(k in info.get('options',('1','2')))
                self.visual.set(info.get('visual',True))
            self.status.configure(text=f'Suchstand geladen: {len(d["pairs"])} unveränderte Treffer.');self.save()
        except Exception as e:messagebox.showerror('Suchstand',str(e))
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
        if not self.tree.pause_loading():
            messagebox.showwarning('Vorschau','Eine Videovorschau wird noch gelesen. Bitte erneut versuchen.');return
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
    def confirm_delete(self,paths,note):
        win=tk.Toplevel(self);win.title('Papierkorb – genaue Dateiliste')
        win.geometry('800x420');win.minsize(420,260);win.transient(self)
        win.columnconfigure(0,weight=1);win.rowconfigure(1,weight=1)
        ttk.Label(win,text=f'{len(paths)} unterschiedliche Dateien in den Papierkorb verschieben?\nNur die unten aufgeführten Dateipfade werden verschoben.'+note,wraplength=390,justify='left',padding=6).grid(row=0,column=0,columnspan=2,sticky='ew')
        box=tk.Listbox(win,exportselection=False)
        sy=ttk.Scrollbar(win,orient='vertical',command=box.yview)
        sx=ttk.Scrollbar(win,orient='horizontal',command=box.xview)
        box.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        box.grid(row=1,column=0,sticky='nsew',padx=(6,0));sy.grid(row=1,column=1,sticky='ns')
        sx.grid(row=2,column=0,sticky='ew',padx=(6,0))
        for p in paths:box.insert('end',p)
        row=ttk.Frame(win,padding=6);row.grid(row=3,column=0,columnspan=2,sticky='ew')
        result=[False]
        def accept():
            result[0]=True;win.destroy()
        cancel=ttk.Button(row,text='Abbrechen',command=win.destroy);cancel.pack(side='right',padx=4)
        ttk.Button(row,text=f'{len(paths)} Dateien in Papierkorb',command=accept).pack(side='right',padx=4)
        win.bind('<Escape>',lambda e:win.destroy())
        win.grab_set();cancel.focus_set();self.wait_window(win)
        return result[0]

    def delete(self,selection=None):
        batch=selection is None
        selection=set(self.checks.file_ids() if batch else selection)
        if self.busy or not selection or not self.data:return
        if getattr(self,'loaded',False):messagebox.showwarning('Suchstand','Bitte erneut suchen.');return
        hidden=len(self.checks.hidden_ids(set(self.tree.get_children()))) if batch else 0
        note=f'\nDavon {hidden} außerhalb des aktuellen Filters.' if hidden else ''
        entries=self.data['entries']
        selected_paths=[entries[i]['path'] for i in sorted(selection)]
        try:
            deletion_plan(self.data,selection,verify_hashes=False)
        except DeletionBlocked as e:
            self.show_blockers(e.issues);return
        if not self.confirm_delete(selected_paths,note):return
        try:
            paths=deletion_plan(self.data,selection)
        except DeletionBlocked as e:
            self.show_blockers(e.issues);return
        except Exception as e:
            messagebox.showerror('Nichts verschoben',str(e)+'\nDeine Häkchen bleiben unverändert.')
            return
        if not self.tree.pause_loading():
            messagebox.showwarning('Vorschau','Eine Videovorschau wird noch gelesen. Nichts wurde verschoben. Häkchen unverändert.');return
        self.blocked.clear()
        try:
            recycle(paths)
            messagebox.showinfo('Papierkorb',f'{len(paths)} Dateien verschoben.')
        except Exception as e:messagebox.showerror('Papierkorb',str(e))
        finally:
            removed={i for i in selection if not os.path.exists(entries[i]['path'])}
            self.checks.remove_files(removed)
            self.data['pairs']=[p for p in self.data['pairs'] if p['a'] not in removed and p['b'] not in removed]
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
                assert len(a.tree.get_children())==2
                a.tree.selection_set(a.tree.get_children()[0]);a.select();a.update()
                a.render_preview();a.update();assert [ids for kind,ids,_,_ in a.tree._blocks if kind=='tiles']==[a.tree.get_children()]
                groupwin=a.inspect();a.update();assert len(groupwin.gallery.ids)==2;groupwin.destroy();a.update()
                win=a.inspect_pair();a.update();assert all(p.source is not None and p.photo is not None for p in win.panes)
                win.panes[0].set_fit(False);assert win.panes[0].photo.width()==100
                win.destroy();a.update()
                seen=[];actual=a.reveal_path;a.reveal_path=seen.append
                for i in (0,1):a.folderbuttons[i].invoke()
                assert seen==[a.data['entries'][a.current[k]]['path'] for k in ('a','b')]
                a.reveal_path=actual
                a.markbuttons[1].invoke(); assert len(a.marked)==1
                assert a.tree.set(str(a.current['b']),'mark')=='☑'
                a.markbuttons[0].invoke(); assert len(a.marked)==2
                a.clear_marks(); assert not a.marked
                confirmation_smoke(a)
                a.geometry('800x500');a.update()
                for widget in [a.deletebutton,*a.markbuttons,*a.renamebuttons]:
                    assert widget.winfo_ismapped() and widget.winfo_rooty()+widget.winfo_height()<=a.winfo_rooty()+a.winfo_height(), 'Action outside window'
                a.zoom(-1);a.zoom(1);a.update()
                a.geometry('640x420');a.update()
                for widget in [a.deletebutton,*a.bulkbuttons,*a.markbuttons,*a.renamebuttons,*a.folderbuttons,*a.singlebuttons,a.tree,a.vscroll,a.hscroll]:
                    assert widget.winfo_ismapped() and widget.winfo_rootx()+widget.winfo_width()<=a.winfo_rootx()+a.winfo_width() and widget.winfo_rooty()+widget.winfo_height()<=a.winfo_rooty()+a.winfo_height(), 'Action outside small window: '+str(widget)
                assert a.tree.winfo_height()>50
                a.geometry('800x500');a.update()
                row=a.tree.get_children()[0]; a.tree.see(row);a.update()
                x,y,w,h=a.tree.bbox(row,'mark');a.tree.event_generate('<Button-1>',x=x+2,y=y+h//2);a.update();assert not a.marked
                a.tree.event_generate('<Button-1>',x=x+w//2,y=y+h//2);a.update()
                assert len(a.marked)==1 and a.tree.set(row,'mark')=='☑'
                a.clear_marks()
                a.rename(0,'Neu benannt'); assert not a.marked
                renamed=Path(a.data['entries'][a.current['a']]['path'])
                assert renamed.name=='Neu benannt.png' and renamed.exists()
                assert len(a.tree.get_children())==2
                a.mark(0); a.rename(0,'Noch ein Name'); assert len(a.marked)==1
                assert Path(a.data['entries'][a.current['a']]['path']).name=='Noch ein Name.png'
                a.clear_marks()
                if '--capture-ui' in sys.argv:
                    from PIL import ImageGrab
                    a.geometry('900x540+20+20');a.update();a.markbuttons[1].invoke();a.lift();a.update();time.sleep(.4)
                    import ctypes
                    hwnd=ctypes.windll.user32.GetAncestor(a.winfo_id(),2)
                    im=ImageGrab.grab(window=hwnd);im.save('UI-Windows-900x540.png')
                    assert im.width>=850 and im.height>=500 and im.getextrema()[0][1]>150, 'Screenshot invalid'
                    a.geometry('640x420+20+20');a.update();time.sleep(.2)
                    ImageGrab.grab(window=hwnd).save('UI-Windows-640x420.png')
            finally:
                a.destroy()
        selection_smoke()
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
            original_ask,original_info,original_error=a.confirm_delete,messagebox.showinfo,messagebox.showerror
            errors=[];confirmations=[]
            try:
                a.confirm_delete=lambda *args,**kw: confirmations.append(args) or True
                messagebox.showinfo=lambda *args,**kw:None
                messagebox.showerror=lambda *args,**kw:errors.append(args)
                saved=Path(d)/'Suchstand.json';saved.write_text(json.dumps(scan([d],threading.Event())),encoding='utf-8')
                a.load(saved);a.update();assert not a.loaded and len(a.tree.get_children())==3
                for iid in a.tree.get_children():
                    if Path(a.data['entries'][int(iid)]['path']) in (other,third):
                        a.toggle_cell(iid)
                assert len(a.marked)==2
                a.deletebutton.invoke();a.update()
                assert not errors,errors
                assert len(confirmations)==1 and set(confirmations[0][0])=={str(other),str(third)} and first.exists() and not other.exists() and not third.exists()
                assert not a.marked and not a.tree.get_children()
            finally:
                a.confirm_delete,messagebox.showinfo,messagebox.showerror=original_ask,original_info,original_error
                a.destroy()
        bulk_recycle_smoke()
        return
    App().mainloop()

def synthetic_pairs(root,n):
    """Only synthetic media in CI. Each pair has different exact content."""
    import shutil
    entries=[];pairs=[]
    for g in range(n):
        p=Path(root)/f'{g:04d}-Original.png';q=Path(root)/f'{g:04d}-Kopie.png'
        Image.new('RGB',(16,16),(g%256,g//256,90)).save(p);shutil.copyfile(p,q)
        for f in (p,q):
            st=f.stat()
            entries.append(dict(path=str(f),size=st.st_size,mtime=st.st_mtime_ns,kind='Foto',w=16,h=16,duration=0))
        pairs.append(dict(a=2*g,b=2*g+1,kind='Exakt',score=100,offset_a=0,offset_b=0,span=0))
    return dict(entries=entries,pairs=pairs,errors=[])

def selection_smoke():
    import tempfile,shutil
    from itertools import combinations
    with tempfile.TemporaryDirectory() as d:
        a=App();a.save=lambda:None
        try:
            a.showpreview.set(False);a.preview_visibility();a.geometry('900x540');a.update()
            a.data=synthetic_pairs(d,500);a.fill();a.update();rows=a.tree.get_children()
            assert len(rows)==1000 and len(a.groups)==500
            def click(row,col='mark',state=0):
                a.tree.see(row);a.update();x,y,w,h=a.tree.bbox(row,col)
                assert w>0 and h>0
                a.tree.event_generate('<ButtonPress-1>',x=x+w//2,y=y+h//2,state=state)
                a.tree.event_generate('<ButtonRelease-1>',x=x+w//2,y=y+h//2,state=state);a.update()
            aa=[r for r in rows if a.rows[r][1]=='A'];bb=[r for r in rows if a.rows[r][1]=='B']
            a.bulkbuttons[0].invoke();assert a.marked==set(map(int,aa))
            click(aa[0]);assert a.marked==set(map(int,aa[1:]))
            click(bb[0]);assert a.marked==set(map(int,aa[1:]))|{int(bb[0])}
            a.bulkbuttons[5].invoke();assert a.marked==set(map(int,bb))
            a.bulkbuttons[3].invoke();assert not a.marked
            a.bulkbuttons[4].invoke();assert len(a.marked)==500
            a.clear_marks()
            click(rows[0]);click(rows[387],state=1);assert len(a.marked)==388
            click(rows[200]);assert len(a.marked)==387
            a.clear_marks();click(rows[10],'left');click(rows[20],'left',4)
            assert set(a.tree.selection())=={rows[10],rows[20]}
            a.set_selected(True);assert a.marked=={int(rows[10]),int(rows[20])}
            click(rows[30],'left',1);assert len(a.tree.selection())==11
            a.tree.focus_force();a.tree.event_generate('<Control-a>');a.update();assert len(a.tree.selection())==1000
            a.clear_marks()
            a.geometry('640x420');a.update()
            for w in [a.deletebutton,*a.bulkbuttons,*a.markbuttons,*a.renamebuttons,*a.singlebuttons,*a.folderbuttons,a.tree,a.vscroll,a.hscroll]:
                assert w.winfo_ismapped() and w.winfo_rootx()+w.winfo_width()<=a.winfo_rootx()+a.winfo_width() and w.winfo_rooty()+w.winfo_height()<=a.winfo_rooty()+a.winfo_height(),str(w)
            assert a.tree.winfo_height()>50
            # Five exact copies: one group, five rows and exactly four B marks.
            base=a.data['entries'][0]
            ids=[0,1]
            for j in range(3):
                p=Path(d)/f'Extra{j}.png';shutil.copyfile(base['path'],p);st=p.stat()
                ids.append(len(a.data['entries']))
                a.data['entries'].append(dict(base,path=str(p),size=st.st_size,mtime=st.st_mtime_ns))
            a.data['pairs']=[dict(a=i,b=j,kind='Exakt',score=100,offset_a=0,offset_b=0,span=0) for i,j in combinations(ids,2)]
            a.fill();a.update();assert len(a.groups)==1 and len(a.tree.get_children())==5
            assert a.current['a']==0 and not a.marked
            a.bulkbuttons[5].invoke();assert a.marked==set(ids)-{0}
            assert a.tree.item('0','tags')[0].endswith('_keep') and a.tree.item(str(ids[1]),'tags')[0].endswith('_marked')
            click(str(ids[2]));assert a.marked==set(ids)-{0,ids[2]}
            click('0');assert a.marked==set(ids)-{ids[2]}
            assert a.tree.set(str(ids[2]),'mark')=='☐'
            a.clear_marks()
            # Enable inline previews and verify every file has one tile, in order.
            a.showpreview.set(True);a.preview_visibility();a.geometry('900x540');a.update()
            tiles=[i for kind,ids2,_,_ in a.tree._blocks if kind=='tiles' for i in ids2]
            assert tiles==list(a.tree.get_children()) and len(tiles)==5
            a.showpreview.set(False);a.preview_visibility();a.update()
            # Similarity chain is shown together, not falsely described as exact.
            a.data['pairs']=[dict(a=0,b=2,kind='Ähnliches Foto',score=None,offset_a=0,offset_b=0,span=0),dict(a=2,b=4,kind='Ähnliches Foto',score=None,offset_a=0,offset_b=0,span=0),dict(a=6,b=7,kind='Exakt',score=100,offset_a=0,offset_b=0,span=0)]
            for i,n in ((0,3000),(2,2000),(4,1000)):a.data['entries'][i]['size']=n
            a.fill();a.update();assert len(a.groups)==2 and len(a.tree.get_children())==5
            assert a.groups[0]['members']==[0,2,4] and 'Indirekt' in a.tree.set('4','kind')
            a.bulkbuttons[5].invoke();assert a.marked=={2,4,7}
            click('2');assert a.marked=={4,7} and a.tree.set('4','mark')=='☑'
            old=set(a.marked);a.filtervar.set('Mit exakten Treffern');a.apply_filter();a.update();assert len(a.tree.get_children())==2 and a.marked==old
            a.filtervar.set('Mit ähnlichen Treffern');a.apply_filter();a.update();assert len(a.tree.get_children())==3 and a.marked==old
            a.filtervar.set('Alle Gruppen');a.apply_filter();a.update();assert len(a.tree.get_children())==5
            a.clear_marks()
        finally:a.destroy()

def bulk_recycle_smoke():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        a=App();a.save=lambda:None
        ask,info,error=a.confirm_delete,messagebox.showinfo,messagebox.showerror
        confirmations=[];errors=[]
        try:
            a.confirm_delete=lambda *args,**kwargs:confirmations.append(args) or True
            messagebox.showinfo=lambda *args,**kwargs:None
            messagebox.showerror=lambda *args,**kwargs:errors.append(args)
            a.showpreview.set(False);a.preview_visibility();a.data=synthetic_pairs(d,388);a.fill();a.update()
            a.bulkbuttons[5].invoke();assert len(a.marked)==388
            keep=[e['path'] for i,e in enumerate(a.data['entries']) if i not in a.marked]
            remove=[a.data['entries'][i]['path'] for i in a.marked]
            a.deletebutton.invoke();a.update()
            assert not errors,errors
            assert len(confirmations)==1 and set(confirmations[0][0])==set(remove) and all(os.path.exists(p) for p in keep) and not any(os.path.exists(p) for p in remove)
            assert not a.marked and not a.tree.get_children()
        finally:
            a.confirm_delete,messagebox.showinfo,messagebox.showerror=ask,info,error
            a.destroy()


def confirmation_smoke(a):
    # Exercise the actual modal: verify exact file list and both buttons.
    from tkinter import Listbox, Toplevel
    paths=[e['path'] for e in a.data['entries']]
    def descendants(w):
        for c in w.winfo_children():
            yield c
            yield from descendants(c)
    def close_modal(accept):
        win=next(w for w in a.winfo_children() if isinstance(w,Toplevel) and w.title()=='Papierkorb – genaue Dateiliste')
        box=next(w for w in descendants(win) if isinstance(w,Listbox))
        assert list(box.get(0,'end'))==paths
        text='Dateien in Papierkorb' if accept else 'Abbrechen'
        next(w for w in descendants(win) if isinstance(w,ttk.Button) and text in w.cget('text')).invoke()
    a.after(100,lambda:close_modal(False));assert not a.confirm_delete(paths,'')
    a.after(100,lambda:close_modal(True));assert a.confirm_delete(paths,'')
    # A safety conflict does not change marks or remove any file.
    a.bulk('a');a.bulk('b')
    before=set(a.checks.cells);confirm,error,block=a.confirm_delete,messagebox.showerror,a.show_blockers
    errors=[]
    try:
        a.confirm_delete=lambda *args:True
        a.show_blockers=lambda issues:errors.extend(issues)
        messagebox.showerror=lambda *args,**kw:errors.append(args)
        a.delete();assert len(errors)==2 and a.checks.cells==before and all(os.path.exists(p) for p in paths)
        win=block(errors);a.update();assert len(a.blocked)==2;win.destroy();a.jump_to_blocked(errors[0][0]);a.update();assert a.filtervar.get()=='Blockierte Gruppen'
        a.filtervar.set('Alle Gruppen');a.apply_filter()
    finally:
        a.confirm_delete=confirm;messagebox.showerror=error;a.show_blockers=block;a.clear_marks()

if __name__=='__main__':main()

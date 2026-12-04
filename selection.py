"""Grouped media list: one physical file, one row and one checkbox."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, font as tkfont
from grouping import make_groups,compare,FileChecks

EXACT_KINDS={'Exakt','Identischer Bildinhalt'}
COLORS=[('#cce8ff','#edf6ff'),('#d7edce','#f1f8ed'),('#ffe2bc','#fff5e8'),('#e5d6fa','#f6f0ff'),('#c4ede7','#eaf9f7'),('#f5d2dc','#fff1f4'),('#f3e7ae','#fcf8df'),('#d4ddea','#f1f5fa')]

class SelectionMixin:
    def setup_selection(self, actions):
        self.groups=[];self.edges={};self.rows={};self.blocked=set();self.group_numbers={}
        self.rendered = set()
        self.checks = FileChecks()
        self.filtervar = tk.StringVar(value="Alle Gruppen")
        self.anchor = None
        self.row_anchor = None
        self.preview_job = None
        self.bulkbuttons = []
        bulk = ttk.Frame(actions)
        bulk.grid(row=2, column=0, columnspan=3, sticky='ew', pady=(2,0))
        specs = [('Alle A', 'a', True, False, False),
                 ('Alle B', 'b', True, False, False),
                 ('A abwählen', 'a', False, False, False),
                 ('B abwählen', 'b', False, False, False),
                 ('Nur A', 'a', True, False, True),
                 ('Nur B', 'b', True, False, True),
                 ('Zeilen A +', 'a', True, True, False),
                 ('Zeilen B +', 'b', True, True, False)]
        for n, (label, side, on, chosen, replace) in enumerate(specs):
            btn = ttk.Button(bulk, text=label, command=lambda s=side,o=on,c=chosen,r=replace:self.bulk(s,o,c,r))
            btn.grid(row=n//4, column=n%4, sticky='ew', padx=1, pady=1)
            bulk.columnconfigure(n%4, weight=1)
            self.bulkbuttons.append(btn)
        self.filterbox=ttk.Combobox(bulk,textvariable=self.filtervar,values=('Alle Gruppen','Mit exakten Treffern','Mit ähnlichen Treffern','Blockierte Gruppen'),state='readonly',width=22)
        self.filterbox.grid(row=2,column=0,columnspan=2,sticky='ew',padx=1,pady=1)
        self.filterbox.bind('<<ComboboxSelected>>',self.apply_filter)
        self.inspectbutton=ttk.Button(bulk,text='Groß vergleichen',command=self.inspect)
        self.inspectbutton.grid(row=2,column=2,columnspan=2,sticky='ew',padx=1,pady=1)
        self.tree.configure(selectmode='extended')
        self.tree.bind('<Control-a>', self.select_all_rows)
        self.tree.bind('<Control-A>', self.select_all_rows)
        self.tree.bind('<space>', self.toggle_focused)
        self.tree.bind('<Button-3>', self.selection_menu)
        self.summary.configure(wraplength=540)


    def select_all_rows(self,event=None):
        if not self.busy:self.tree.selection_set(self.tree.get_children())
        return 'break'

    def toggle_focused(self,event=None):
        if not self.busy:self.toggle_cell(self.tree.focus())
        return 'break'

    def selection_menu(self,event):
        if self.busy:return
        iid=self.tree.identify_row(event.y)
        if iid not in self.rows:return
        if iid not in self.tree.selection():self.tree.selection_set(iid)
        self.tree.focus(iid);self.select()
        menu=tk.Menu(self,tearoff=False)
        for on in (True,False):
            menu.add_command(label='Gewählte Dateien '+('markieren' if on else 'abwählen'),
                command=lambda o=on:self.set_selected(o))
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release()

    def set_selected(self,on):
        self.checks.set([int(r) for r in self.tree.selection() if r in self.rows],on)
        self.update_summary()

    def fill(self):
        if self.preview_job is not None:
            self.after_cancel(self.preview_job);self.preview_job=None
        for iid in self.rows:
            if self.tree.exists(iid):self.tree.delete(iid)
        self.current=None;self.anchor=None;self.row_anchor=None
        self.groups,self.edges=make_groups(self.data)
        self.rows={};self.rendered=set();self.group_numbers={}
        offsets={}
        if self.data:
            entries=self.data['entries']
            for n,g in enumerate(self.groups,1):
                ids=g['members'];a=ids[0]
                for i in ids:self.group_numbers[i]=n
                offsets[a]=next((compare(a,i,self.edges)['offset_a'] for i in ids[1:] if tuple(sorted((a,i))) in self.edges),0)
                for pos,i in enumerate(ids):
                    iid=str(i);e=entries[i];role='A' if i==a else 'B'
                    self.rows[iid]=(g,role)
                    p=compare(a,i,self.edges) if i!=a else None
                    if p is not None:offsets[i]=p['offset_b']
                    displayrole='A' if pos==0 else f'B{pos}'
                    kind=('Exakt / Bildinhalt' if g['kinds']<=EXACT_KINDS else 'Ähnlich / gemischt') if p is None else p['kind']
                    detail=f'{e["w"]} × {e["h"]}' if e['w'] and e['h'] else '–'
                    if e['kind']=='Video':detail+=f' | {int(e["duration"])//60:02d}:{int(e["duration"])%60:02d}'
                    self.tree.insert('','end',iid=iid,values=('☐',f'{n} · {displayrole} ({len(ids)})',Path(e['path']).name,kind,f'{e["size"]/1048576:.2f} MB',detail,e['path']),tags=(f'g{(n-1)%len(COLORS)}_keep',))
        for n,(keep,marked) in enumerate(COLORS):
            self.tree.tag_configure(f'g{n}_keep',background=keep,foreground='#142331')
            self.tree.tag_configure(f'g{n}_marked',background=marked,foreground='#142331')
        self.tree.set_media(self.data['entries'] if self.data else [],{str(i):n for i,n in self.group_numbers.items()},offsets)
        self.blocked.intersection_update(int(r) for r in self.rows)
        self.checks.cells.intersection_update(int(r) for r in self.rows)
        self.apply_filter()
        self.update_summary(force=True)

    def apply_filter(self,event=None):
        if self.busy and event is not None:return
        choice=self.filtervar.get()
        for iid,(g,_) in self.rows.items():
            kinds=g['kinds']
            visible=choice=='Alle Gruppen' or (choice=='Mit exakten Treffern' and bool(kinds&EXACT_KINDS)) or (choice=='Mit ähnlichen Treffern' and bool(kinds-EXACT_KINDS)) or (choice=='Blockierte Gruppen' and bool(set(g['members'])&self.blocked))
            if visible:self.tree.move(iid,'','end')
            else:self.tree.detach(iid)
        self.anchor=None;self.row_anchor=None
        rows=self.tree.get_children()
        if rows:self.tree.selection_set(rows[0]);self.tree.focus(rows[0]);self.tree.see(rows[0]);self.select()
        else:self.tree.selection_remove(self.tree.selection());self.current=None;self.schedule_preview()
        self.update_summary()

    def tree_click(self,event):
        if self.busy:return
        region=self.tree.identify_region(event.x,event.y)
        if region=='thumbnail':
            iid=self.tree.thumbnail_at(event.x,event.y)
            if iid in self.rows:
                self.tree.selection_set(iid);self.tree.focus(iid);self.tree.focus_set();self.select()
            return 'break'
        if region!='cell':return
        iid=self.tree.identify_row(event.y);col=self.tree.identify_column(event.x)
        if iid not in self.rows:return
        if col=='#1' and self.hit_checkbox(iid,event.x,event.y):
            self.toggle_cell(iid,bool(event.state&1));return 'break'
        rows=self.tree.get_children()
        if event.state&1 and self.row_anchor in rows:
            a,b=sorted((rows.index(self.row_anchor),rows.index(iid)))
            if event.state&4:self.tree.selection_add(rows[a:b+1])
            else:self.tree.selection_set(rows[a:b+1])
        elif event.state&4:
            self.tree.selection_toggle(iid);self.row_anchor=iid
        else:self.tree.selection_set(iid);self.row_anchor=iid
        self.tree.focus(iid);self.tree.focus_set();self.select()
        return 'break'

    def hit_checkbox(self,iid,x,y):
        rect=self.tree.bbox(iid,'mark')
        if not rect:return False
        bx,by,w,h=rect
        f=self.tree._font
        # Match the centered glyph, not the surrounding cell.
        halfw=max(f.measure('☐'),f.measure('☑'))/2
        halfh=min(h/2,f.metrics('linespace')/2)
        return abs(x-(bx+w/2))<=halfw+1 and abs(y-(by+h/2))<=halfh

    def toggle_cell(self,iid,span=False):
        if self.busy or iid not in self.rows:return
        on=int(iid) not in self.checks.cells
        rows=self.tree.get_children()
        if span and self.anchor in rows:
            a,b=sorted((rows.index(self.anchor),rows.index(iid)))
            targets=rows[a:b+1];self.tree.selection_set(targets)
        else:
            targets=[iid];self.anchor=iid
            if iid not in self.tree.selection():self.tree.selection_set(iid)
        self.checks.set([int(r) for r in targets],on)
        self.tree.focus(iid);self.tree.focus_set();self.select();self.update_summary()

    def bulk(self,side,on=True,chosen=False,replace=False):
        if self.busy:return
        rows=self.tree.selection() if chosen else self.tree.get_children()
        targets=[int(r) for r in rows if r in self.rows and self.rows[r][1]==side.upper()]
        if replace:self.checks.clear()
        self.checks.set(targets,on);self.update_summary()

    def select(self,event=None):
        sel=self.tree.selection();focus=self.tree.focus()
        iid=focus if focus in sel else (sel[0] if sel else None)
        if not self.data or iid not in self.rows:
            self.current=None;self.schedule_preview();self.update_summary();return
        group,role=self.rows[iid];ids=group['members'];a=ids[0];b=int(iid) if role=='B' else ids[1]
        candidate=compare(a,b,self.edges)
        if candidate!=self.current:
            self.current=candidate
            self.detail.configure(text=f'{len(ids)} Dateien | {candidate["kind"]} | Kräftiger Farbton = nicht markiert')
            self.schedule_preview()
        self.update_summary()

    def group_for_current(self):
        if not self.current:return None
        return self.rows.get(str(self.current['a']),(None,None))[0]

    def group_offsets(self,g):
        a=g['members'][0]
        offsets={a:self.current['offset_a'] if self.current else 0}
        for i in g['members'][1:]:offsets[i]=compare(a,i,self.edges)['offset_b']
        return offsets

    def select_file(self,i):
        r=str(i)
        if r not in self.tree.get_children():return
        self.tree.selection_set(r);self.tree.focus(r);self.tree.see(r);self.select()

    def schedule_preview(self):
        # Inline previews are drawn independently of the selected file.
        pass

    def render_preview(self):
        self.tree.refresh_layout()

    def jump_to_blocked(self,i):
        if str(i) not in self.rows:return
        self.filtervar.set('Blockierte Gruppen');self.apply_filter()
        self.select_file(i)

    def show_blockers(self,issues):
        self.blocked={i for i,_ in issues}
        win=tk.Toplevel(self);win.title('Löschschutz – blockierte Gruppen');win.geometry('850x380');win.minsize(420,260);win.transient(self)
        win.columnconfigure(0,weight=1);win.rowconfigure(1,weight=1)
        nums={self.group_numbers.get(i) for i,_ in issues};nums.discard(None)
        ttk.Label(win,text=f'{len(nums)} Gruppen, {len(issues)} Dateien blockiert. Nichts wurde verschoben. Häkchen unverändert.',padding=6,wraplength=550).grid(row=0,column=0,columnspan=2,sticky='ew')
        box=tk.Listbox(win,exportselection=False);sy=ttk.Scrollbar(win,orient='vertical',command=box.yview);sx=ttk.Scrollbar(win,orient='horizontal',command=box.xview)
        box.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        box.grid(row=1,column=0,sticky='nsew',padx=(6,0));sy.grid(row=1,column=1,sticky='ns');sx.grid(row=2,column=0,sticky='ew')
        for i,reason in issues:
            box.insert('end',f'Gruppe {self.group_numbers.get(i,"–")} | {reason} | {self.data["entries"][i]["path"]}')
        def jump(event=None):
            if box.curselection():
                i=issues[box.curselection()[0]][0]
                win.destroy();self.jump_to_blocked(i)
        def all_groups():
            win.destroy();self.filtervar.set('Blockierte Gruppen');self.apply_filter()
        bar=ttk.Frame(win,padding=6);bar.grid(row=3,column=0,columnspan=2,sticky='ew')
        ttk.Button(bar,text='Zur gewählten Gruppe',command=jump).pack(side='left',padx=3)
        ttk.Button(bar,text='Alle blockierten Gruppen anzeigen',command=all_groups).pack(side='left',padx=3)
        ttk.Button(bar,text='Schließen',command=win.destroy).pack(side='right')
        box.bind('<Double-Button-1>',jump)
        if issues:box.selection_set(0)
        win.grab_set()
        return win

    def mark(self,k):
        if self.busy or self.current is None:return
        i=self.current[('a','b')[k]]
        self.checks.set([i],i not in self.checks.cells);self.update_summary()

    def clear_marks(self):
        if not self.busy:self.checks.clear();self.update_summary()

    def update_summary(self,force=False):
        self.marked=self.checks.file_ids()
        n=len(self.marked);visible=set(self.tree.get_children())
        total=sum(self.data['entries'][i]['size'] for i in self.marked) if self.data else 0
        hidden=len(self.checks.hidden_ids(visible))
        extra=f' | {hidden} außerhalb Filter' if hidden else ''
        self.summary.configure(text=f'{n} markiert | {total/1048576:.2f} MB | {len(visible)} Dateien'+extra)
        self.deletebutton.configure(text=f'{n} löschen → Papierkorb',state='normal' if n and not self.busy else 'disabled')
        enabled=self.current is not None and not self.busy
        for i,k in enumerate(('a','b')):
            self.markvars[i].set(bool(self.current and self.current[k] in self.marked))
            for widgets in (self.markbuttons,self.renamebuttons,self.folderbuttons,self.singlebuttons):
                widgets[i].configure(state='normal' if enabled else 'disabled')
        for btn in self.bulkbuttons:btn.configure(state='normal' if visible and not self.busy else 'disabled')
        self.filterbox.configure(state='disabled' if self.busy else 'readonly')
        self.inspectbutton.configure(state='normal' if enabled else 'disabled')
        changed={int(r) for r in self.rows} if force else self.rendered.symmetric_difference(self.marked)
        for i in changed:
            if str(i) in self.rows:
                self.tree.set(str(i),'mark','☑' if i in self.marked else '☐')
                n=(self.group_numbers[i]-1)%len(COLORS)
                self.tree.item(str(i),tags=(f'g{n}_'+('marked' if i in self.marked else 'keep'),))
        self.rendered=set(self.marked)

    def review(self):
        if self.busy or not self.marked:return
        win=tk.Toplevel(self);win.title('Markierte Dateien – eindeutige Pfade');win.geometry('850x400');win.transient(self)
        panel=ttk.Frame(win);panel.pack(fill='both',expand=True)
        panel.rowconfigure(0,weight=1);panel.columnconfigure(0,weight=1)
        box=tk.Listbox(panel,selectmode='extended',exportselection=False)
        sy=ttk.Scrollbar(panel,orient='vertical',command=box.yview);sx=ttk.Scrollbar(panel,orient='horizontal',command=box.xview)
        box.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        box.grid(row=0,column=0,sticky='nsew');sy.grid(row=0,column=1,sticky='ns');sx.grid(row=1,column=0,sticky='ew')
        ids=[]
        def refresh():
            ids[:]=sorted(self.marked,key=lambda i:self.data['entries'][i]['path'].casefold());box.delete(0,'end')
            for i in ids:box.insert('end',self.data['entries'][i]['path'])
        def unmark():
            self.checks.remove_files({ids[n] for n in box.curselection()});self.update_summary();refresh()
        box.bind('<Control-a>',lambda e:(box.selection_set(0,'end'),'break')[1])
        ttk.Button(win,text='Gewählte Dateien abwählen',command=unmark).pack(side='left',padx=6,pady=6)
        ttk.Button(win,text='Zurück',command=win.destroy).pack(side='right',padx=6,pady=6)
        refresh();win.grab_set()

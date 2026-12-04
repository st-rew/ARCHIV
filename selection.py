"""A/B comparisons with independent cell selections."""
from collections import defaultdict
from pathlib import Path
import os
import tkinter as tk
from tkinter import ttk
from checks import Checks


def priority(e,i):
    # Full video duration is more important than compression/byte count.
    return (e.get('duration',0) if e['kind']=='Video' else 0,e['size'],e.get('w',0)*e.get('h',0),-i)


def display_pairs(data, exists=os.path.exists):
    """Compress exact cliques to a star of verified *direct* edges.

    Other comparisons remain visible. A is the preferred (larger/full-length) file.
    No inferred similarity is added, and all files in a live direct match remain visible.
    """
    if not data:
        return {}
    entries = data['entries']
    live = {i for i, e in enumerate(entries) if exists(e['path'])}
    exact = defaultdict(dict)
    other = {}
    def oriented(p, a, b):
        q = dict(p)
        if priority(entries[a],a)<priority(entries[b],b): a,b=b,a
        if p['a'] != a:
            q['offset_a'], q['offset_b'] = p['offset_b'], p['offset_a']
        q['a'], q['b'] = a, b
        return q
    for n, p in enumerate(data['pairs']):
        a, b = p['a'], p['b']
        if a not in live or b not in live or a == b:
            continue
        if p['kind'] == 'Exakt':
            exact[a][b] = (str(n), p)
            exact[b][a] = (str(n), p)
        else:
            other[str(n)] = oriented(p, a, b)
    out = {}
    remaining = set(exact)
    # Each star uses only actual direct edges. A missing edge is never inferred.
    for anchor in sorted(exact,key=lambda i:priority(entries[i],i),reverse=True):
        if anchor not in remaining:
            continue
        neighbors = sorted(remaining.intersection(exact[anchor]))
        if not neighbors:
            continue
        for i in neighbors:
            iid, p = exact[anchor][i]
            out[iid] = oriented(p, i, anchor)
        remaining.difference_update(neighbors)
        remaining.discard(anchor)
    # Non-clique imported data: retain any otherwise unrepresented matched file.
    shown = {p[k] for p in out.values() for k in ('a', 'b')}
    for i in sorted(set(exact) - shown):
        j = min(exact[i]); iid, p = exact[i][j]
        out[iid] = oriented(p, i, j)
    out.update(other)
    return dict(sorted(out.items(),key=lambda item:(item[1]['kind']!='Exakt',-entries[item[1]['a']]['size'],int(item[0]))))


class SelectionMixin:
    def setup_selection(self, actions):
        self.visible_pairs = {}
        self.cells = defaultdict(list)
        self.rendered = set()
        self.checks = Checks()
        self.filtervar = tk.StringVar(value="Alle Treffer")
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
        self.filterbox=ttk.Combobox(bulk,textvariable=self.filtervar,values=('Alle Treffer','Nur exakt','Nur ähnlich / Ausschnitte'),state='readonly',width=22)
        self.filterbox.grid(row=2,column=0,columnspan=2,sticky='ew',padx=1,pady=1)
        self.filterbox.bind('<<ComboboxSelected>>',self.apply_filter)
        self.inspectbutton=ttk.Button(bulk,text='Groß vergleichen',command=self.inspect)
        self.inspectbutton.grid(row=2,column=2,columnspan=2,sticky='ew',padx=1,pady=1)
        self.tree.configure(selectmode='extended')
        self.tree.bind('<Control-a>', self.select_all_rows)
        self.tree.bind('<Control-A>', self.select_all_rows)
        self.tree.bind('<space>', self.toggle_focused)
        self.tree.bind('<Button-3>', self.selection_menu)
        self.tree.heading('mark_a', text='A löschen')
        self.tree.heading('mark_b', text='B löschen')
        for key in ('mark_a','mark_b'):
            self.tree.column(key, width=82, minwidth=82)
        self.summary.configure(wraplength=540)

    def select_all_rows(self, event=None):
        if not self.busy:
            self.tree.selection_set(self.tree.get_children())
        return 'break'

    def toggle_focused(self, event=None):
        if not self.busy and self.tree.focus() in self.visible_pairs:
            self.toggle_cell(self.tree.focus(), 'a')
        return 'break'

    def selection_menu(self, event):
        if self.busy:
            return
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.select()
        menu = tk.Menu(self, tearoff=False)
        for side in ('a','b'):
            for on in (True,False):
                menu.add_command(label=f'Gewählte Zeilen: {side.upper()} '+('markieren' if on else 'abwählen'),
                                 command=lambda s=side,o=on:self.bulk(s,o,True))
        try: menu.tk_popup(event.x_root,event.y_root)
        finally: menu.grab_release()

    def fill(self):
        if self.preview_job is not None:
            self.after_cancel(self.preview_job); self.preview_job = None
        # Detached (filtered) rows are still real Treeview items.
        for iid in self.visible_pairs:
            if self.tree.exists(iid): self.tree.delete(iid)
        self.current = None; self.anchor = None; self.row_anchor = None
        self.visible_pairs = display_pairs(self.data)
        self.cells = defaultdict(list); self.rendered = set()
        for pv in self.pv: pv.clear()
        if self.data:
            entries = self.data['entries']
            for iid, p in self.visible_pairs.items():
                a,b = entries[p['a']],entries[p['b']]
                self.cells[p['a']].append((iid,'a')); self.cells[p['b']].append((iid,'b'))
                self.tree.insert('', 'end', iid=iid, values=('','',Path(a['path']).name,Path(b['path']).name,p['kind'], '–' if p['score'] is None else str(p['score'])+' %',f'{a["size"]/1048576:.2f} MB',f'{b["size"]/1048576:.2f} MB'))
        self.checks.reconcile(self.visible_pairs)
        self.detail.configure(text='A: größer/länger. Häkchen sind unabhängig. Dateiliste vor dem Löschen prüfen.')
        self.apply_filter()
        self.update_summary(force=True)
        rows = self.tree.get_children()
        if rows:
            self.tree.selection_set(rows[0]); self.tree.focus(rows[0]); self.select()

    def apply_filter(self,event=None):
        if self.busy and event is not None:return
        choice=self.filtervar.get()
        for iid,p in self.visible_pairs.items():
            visible=choice=='Alle Treffer' or (choice=='Nur exakt')==(p['kind']=='Exakt')
            if visible:self.tree.move(iid,'','end')
            else:self.tree.detach(iid)
        self.anchor=None;self.row_anchor=None
        rows=self.tree.get_children()
        if rows:self.tree.selection_set(rows[0]);self.tree.focus(rows[0]);self.select()
        else:self.tree.selection_remove(self.tree.selection());self.current=None;self.schedule_preview()
        self.update_summary()

    def set_cells(self, cells, on):
        self.checks.set(self.visible_pairs,cells,on)

    def tree_click(self,event):
        if self.busy or self.tree.identify_region(event.x,event.y)!='cell':
            return
        iid=self.tree.identify_row(event.y); col=self.tree.identify_column(event.x)
        if iid in self.visible_pairs and col in ('#1','#2'):
            side='a' if col=='#1' else 'b'
            self.toggle_cell(iid,side, bool(event.state & 1))
            return 'break'
        if iid in self.visible_pairs:
            if event.state & 1 and self.row_anchor in self.visible_pairs:
                rows=self.tree.get_children(); a,b=sorted((rows.index(self.row_anchor),rows.index(iid)))
                if event.state & 4:self.tree.selection_add(rows[a:b+1])
                else:self.tree.selection_set(rows[a:b+1])
            elif event.state & 4:
                self.tree.selection_toggle(iid);self.row_anchor=iid
            else:
                self.tree.selection_set(iid);self.row_anchor=iid
            self.tree.focus(iid);self.tree.focus_set();self.select()
            return 'break'

    def toggle_cell(self,iid,side,span=False):
        if self.busy or iid not in self.visible_pairs:
            return
        on=not self.checks.is_checked(self.visible_pairs,iid,side)
        if span and self.anchor and self.anchor[1]==side and self.anchor[0] in self.visible_pairs:
            rows=self.tree.get_children(); a,b=sorted((rows.index(self.anchor[0]),rows.index(iid)))
            cells=[(r,side) for r in rows[a:b+1]]
            self.tree.selection_set(rows[a:b+1])
        else:
            cells=[(iid,side)]; self.anchor=(iid,side)
            if iid not in self.tree.selection():self.tree.selection_set(iid)
        self.tree.focus(iid); self.tree.focus_set()
        self.set_cells(cells,on)
        self.select();self.update_summary()

    def bulk(self,side,on=True,chosen=False,replace=False):
        if self.busy:return
        rows=self.tree.selection() if chosen else self.tree.get_children()
        cells=[(r,side) for r in rows if r in self.visible_pairs]
        if replace:self.checks.clear()
        self.set_cells(cells,on)
        self.update_summary()

    def select(self,event=None):
        sel=self.tree.selection(); focus=self.tree.focus()
        if not sel or not self.data:
            self.current=None; self.update_summary(); return
        iid=focus if focus in sel else sel[0]
        candidate=self.visible_pairs.get(iid)
        if candidate is not self.current:
            self.current=candidate
            if candidate:
                self.detail.configure(text=f'{candidate["kind"]} | Start A/B {candidate["offset_a"]:.1f}/{candidate["offset_b"]:.1f} s | Häkchen unabhängig')
            self.schedule_preview()
        self.update_summary()

    def schedule_preview(self):
        if self.preview_job is not None:
            self.after_cancel(self.preview_job); self.preview_job=None
        for pv in self.pv:pv.clear()
        if self.current and self.showpreview.get() and self.winfo_height()>=440:
            self.preview_job=self.after(200,self.render_preview)

    def render_preview(self):
        self.preview_job=None
        if self.busy or not self.current or not self.showpreview.get() or self.winfo_height()<440:return
        for pv,k in zip(self.pv,('a','b')):
            pv.show(self.data['entries'][self.current[k]],self.current['offset_'+k])

    def mark(self,k):
        if self.busy or self.current is None:return
        side=('a','b')[k]
        iid=next((r for r,p in self.visible_pairs.items() if p is self.current),None)
        if iid is not None:self.set_cells([(iid,side)],not self.checks.is_checked(self.visible_pairs,iid,side))
        self.update_summary()

    def clear_marks(self):
        if not self.busy:self.checks.clear();self.update_summary()

    def update_summary(self,force=False):
        self.marked=self.checks.file_ids()
        total=sum(self.data['entries'][i]['size'] for i in self.marked) if self.data else 0
        n=len(self.marked)
        visible=set(self.tree.get_children())
        hidden=len(self.checks.hidden_ids(visible))
        extra=f' | {hidden} außerhalb Filter' if hidden else ''
        self.summary.configure(text=f'{n} Dateien | {len(self.checks.cells)} Häkchen | {total/1048576:.2f} MB'+extra)
        self.deletebutton.configure(text=f'{n} löschen → Papierkorb',state='normal' if n and not self.busy else 'disabled')
        enabled=self.current is not None and not self.busy
        iid=next((r for r,p in self.visible_pairs.items() if p is self.current),None) if self.current else None
        for i,k in enumerate(('a','b')):
            self.markvars[i].set(bool(iid is not None and self.checks.is_checked(self.visible_pairs,iid,k)))
            for widgets in (self.markbuttons,self.renamebuttons,self.folderbuttons,self.singlebuttons):
                widgets[i].configure(state='normal' if enabled else 'disabled')
        for btn in self.bulkbuttons:
            btn.configure(state='normal' if visible and not self.busy else 'disabled')
        self.filterbox.configure(state='disabled' if self.busy else 'readonly')
        self.inspectbutton.configure(state='normal' if enabled else 'disabled')
        now=set(self.checks.cells)
        changed={(r,k,self.visible_pairs[r][k]) for r in self.visible_pairs for k in ('a','b')} if force else self.rendered.symmetric_difference(now)
        for row,side,i in changed:
            if row in self.visible_pairs and self.visible_pairs[row][side]==i:
                self.tree.set(row,'mark_'+side,'☑' if (row,side,i) in now else '☐')
        self.rendered=now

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
        ttk.Button(win,text='Alle Häkchen der gewählten Dateien entfernen',command=unmark).pack(side='left',padx=6,pady=6)
        ttk.Button(win,text='Zurück',command=win.destroy).pack(side='right',padx=6,pady=6)
        refresh();win.grab_set()

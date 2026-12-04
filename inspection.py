"""Read-only full-size comparison and precise Windows Explorer selection."""
import os
import ctypes
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageOps, ImageTk
import cv2


def reveal_file(path):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise OSError('Datei nicht mehr vorhanden: ' + path)
    if os.name != 'nt':
        raise OSError('Explorer ist nur unter Windows verfügbar.')
    import pythoncom
    pythoncom.CoInitialize()
    pidl = ctypes.c_void_p()
    try:
        shell = ctypes.windll.shell32
        parse = shell.SHParseDisplayName
        parse.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong, ctypes.c_void_p]
        parse.restype = ctypes.c_long
        select = shell.SHOpenFolderAndSelectItems
        select.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong]
        select.restype = ctypes.c_long
        hr = parse(path, None, ctypes.byref(pidl), 0, None)
        if hr < 0: raise OSError(f'Datei nicht gefunden (0x{hr & 0xffffffff:08X})')
        hr = select(pidl, 0, None, 0)
        if hr < 0: raise OSError(f'Explorer konnte Datei nicht auswählen (0x{hr & 0xffffffff:08X})')
    finally:
        if pidl.value:
            free = ctypes.windll.ole32.CoTaskMemFree
            free.argtypes = [ctypes.c_void_p]
            free.restype = None
            free(pidl)
        pythoncom.CoUninitialize()


def read_image(entry, offset):
    if entry['kind'] == 'Foto':
        with Image.open(entry['path']) as im:
            return ImageOps.exif_transpose(im).convert('RGB')
    cap = cv2.VideoCapture(entry['path'])
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(offset)*1000)
        ok, frame = cap.read()
        if not ok: raise OSError('Videobild nicht lesbar')
        return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    finally:
        cap.release()


class ImagePane(ttk.Frame):
    def __init__(self, parent, entry, offset, side, reveal):
        super().__init__(parent, padding=4)
        self.source = None; self.photo = None; self.fit = True
        self.columnconfigure(0, weight=1); self.rowconfigure(2, weight=1)
        ttk.Label(self, text=f'{side}: {Path(entry["path"]).name}').grid(row=0,column=0,columnspan=2,sticky='w')
        path = ttk.Entry(self); path.insert(0,entry['path']); path.configure(state='readonly')
        path.grid(row=1,column=0,columnspan=2,sticky='ew',pady=3)
        self.canvas = tk.Canvas(self, background='#222222', highlightthickness=0, width=220, height=180)
        sy = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        sx = ttk.Scrollbar(self, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        self.canvas.grid(row=2,column=0,sticky='nsew'); sy.grid(row=2,column=1,sticky='ns'); sx.grid(row=3,column=0,sticky='ew')
        controls = ttk.Frame(self); controls.grid(row=4,column=0,columnspan=2,sticky='ew',pady=4)
        ttk.Button(controls,text='Einpassen',command=lambda:self.set_fit(True)).pack(side='left')
        ttk.Button(controls,text='100 %',command=lambda:self.set_fit(False)).pack(side='left')
        ttk.Button(controls,text='Im Explorer zeigen',command=lambda:reveal(entry['path'])).pack(side='right')
        self.info = ttk.Label(self,text='');self.info.grid(row=5,column=0,columnspan=2,sticky='w')
        try:
            self.source = read_image(entry,offset)
            self.info.configure(text=f'{self.source.width} × {self.source.height} Pixel | {entry["size"]/1048576:.2f} MB')
        except Exception as err:
            self.info.configure(text=f'Vorschau nicht lesbar: {err}')
        self.canvas.bind('<Configure>',lambda e:self.draw() if self.fit else None)
        self.canvas.bind('<ButtonPress-1>',lambda e:self.canvas.scan_mark(e.x,e.y))
        self.canvas.bind('<B1-Motion>',lambda e:self.canvas.scan_dragto(e.x,e.y,gain=1))
        self.draw()

    def set_fit(self,fit):
        self.fit=fit;self.draw()

    def draw(self):
        if self.source is None:return
        im=self.source
        w=max(1,self.canvas.winfo_width());h=max(1,self.canvas.winfo_height())
        if self.fit:
            im=im.copy();im.thumbnail((w,h),Image.Resampling.LANCZOS)
        self.photo=ImageTk.PhotoImage(im,master=self.canvas)
        self.canvas.delete('all')
        self.canvas.create_image(max(0,(w-im.width)//2),max(0,(h-im.height)//2),anchor='nw',image=self.photo)
        self.canvas.configure(scrollregion=(0,0,max(w,im.width),max(h,im.height)))
        self.canvas.xview_moveto(0);self.canvas.yview_moveto(0)


def show_comparison(parent, entries, pair, reveal):
    win=tk.Toplevel(parent);win.title('Bilder / Videobilder vergleichen – A und B')
    win.geometry(f'{min(1100,parent.winfo_screenwidth()-60)}x{min(740,parent.winfo_screenheight()-100)}')
    win.minsize(580,340);win.columnconfigure((0,1),weight=1,uniform='image');win.rowconfigure(0,weight=1)
    panes=[]
    for i,side in enumerate(('a','b')):
        p=ImagePane(win,entries[pair[side]],pair['offset_'+side],side.upper(),reveal)
        p.grid(row=0,column=i,sticky='nsew');panes.append(p)
    win.panes=panes
    ttk.Button(win,text='Schließen',command=win.destroy).grid(row=1,column=0,columnspan=2,pady=4)
    win.bind('<Escape>',lambda e:win.destroy())
    return win


def bind_tree_inspection(tree, normal_click, inspect):
    """Never interpret a modified click or a different row as a double-click."""
    previous = [None]
    def location(e):
        region=tree.identify_region(e.x,e.y)
        if region=='thumbnail' and hasattr(tree,'thumbnail_at'):return tree.thumbnail_at(e.x,e.y),'#0'
        if region!='cell':return None
        return tree.identify_row(e.y),tree.identify_column(e.x)
    def first(e):
        previous[0]=location(e) if not e.state & 5 else None
        return normal_click(e)
    def double(e):
        loc=location(e)
        if loc and loc[1] in ('#0','#3','#4') and loc==previous[0] and not e.state & 5:
            previous[0]=None
            normal_click(e);inspect();return 'break'
        return first(e)
    tree.bind('<Button-1>',first)
    tree.bind('<Double-Button-1>',double)

import os, ctypes
from ctypes import wintypes
def recycle(paths):
    if os.name!='nt': raise OSError('Nur unter Windows verfügbar')
    import pythoncom
    from win32com.shell import shell, shellcon
    class Info(ctypes.Structure):
        _fields_=[('cbSize',wintypes.DWORD),('i64Size',ctypes.c_longlong),('i64NumItems',ctypes.c_longlong)]
    for p in paths:
        root=os.path.splitdrive(os.path.abspath(p))[0]+'\\'
        if ctypes.windll.kernel32.GetDriveTypeW(root)!=3: raise OSError('Nur feste lokale Laufwerke: '+p)
        info=Info(); info.cbSize=ctypes.sizeof(info)
        if ctypes.windll.shell32.SHQueryRecycleBinW(root,ctypes.byref(info))!=0: raise OSError('Papierkorb nicht verfügbar: '+root)
    pythoncom.CoInitialize()
    try:
        op=pythoncom.CoCreateInstance(shell.CLSID_FileOperation,None,pythoncom.CLSCTX_ALL,shell.IID_IFileOperation)
        # Explicit recycle-only flag, fail early, no permanent-delete fallback.
        op.SetOperationFlags(0x00080000|0x00100000|0x20000000|shellcon.FOF_NOERRORUI|shellcon.FOF_SILENT)
        for p in paths:
            op.DeleteItem(shell.SHCreateItemFromParsingName(p,None,shell.IID_IShellItem),None)
        result=op.PerformOperations()
        if result or op.GetAnyOperationsAborted(): raise OSError('Papierkorboperation nicht vollständig ausgeführt')
        if any(os.path.exists(p) for p in paths): raise OSError('Einige Dateien wurden nicht verschoben')
    finally: pythoncom.CoUninitialize()

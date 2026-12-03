"""¿Está abierto un programa? (CS2, Steam…) sin tocar ese programa.

Usa la instantánea de procesos de Windows (CreateToolhelp32Snapshot / Process32Next): solo lee la
lista de nombres de los procesos en marcha. No abre ningún proceso, no pide permisos sobre él ni
lee su memoria (a diferencia de tasklist, que consulta datos de cada proceso para mostrarlos).
"""
import ctypes
from ctypes import wintypes

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def process_names():
    """Nombres (en minúsculas) de los programas en marcha."""
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return set()
    names = set()
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = _k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            names.add(e.szExeFile.lower())
            ok = _k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k32.CloseHandle(snap)
    return names


def is_running(exe):
    try:
        return exe.lower() in process_names()
    except OSError:
        return False


_iphlp = ctypes.WinDLL("iphlpapi")
_iphlp.GetExtendedTcpTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                                       wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
_iphlp.GetExtendedTcpTable.restype = wintypes.DWORD
AF_INET = 2
TCP_TABLE_BASIC_LISTENER = 0


def tcp_listening(port):
    """¿Hay algún programa escuchando en ese puerto TCP (IPv4)? Lee la tabla de conexiones de Windows
    sin conectarse: hay programas, como VConsole de CS2, que solo admiten un cliente y cortan al
    siguiente si alguien abre y cierra una conexión para «probar»."""
    size = wintypes.DWORD(0)
    _iphlp.GetExtendedTcpTable(None, ctypes.byref(size), False, AF_INET, TCP_TABLE_BASIC_LISTENER, 0)
    for _ in range(3):
        buf = ctypes.create_string_buffer(size.value + 1024)
        size = wintypes.DWORD(len(buf))
        r = _iphlp.GetExtendedTcpTable(buf, ctypes.byref(size), False, AF_INET, TCP_TABLE_BASIC_LISTENER, 0)
        if r == 0:
            break
    else:
        return False
    n = int.from_bytes(buf.raw[:4], "little")
    for i in range(n):   # MIB_TCPROW: estado, ip local, puerto local, ip remota, puerto remoto (5 DWORD)
        off = 4 + i * 20
        lport = int.from_bytes(buf.raw[off + 8:off + 10], "big")
        if lport == port:
            return True
    return False

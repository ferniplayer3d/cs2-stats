"""Abrir la página de la app en Chrome (si está instalado) o, si no, en el navegador predeterminado.

Windows puede tener otro navegador como predeterminado (p. ej. Edge); el usuario quiere verla en Chrome.
"""
import os
import subprocess
import webbrowser
from pathlib import Path

_KEYS = [r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"]


def chrome_path():
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for k in _KEYS:
                try:
                    with winreg.OpenKey(root, k) as h:
                        p = Path(winreg.QueryValue(h, None))
                        if p.exists():
                            return p
                except OSError:
                    continue
    except ImportError:
        pass
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if p.exists():
                return p
    return None


def open_url(url):
    """Abre una pestaña nueva con la página (en Chrome si existe)."""
    ch = chrome_path()
    if ch:
        try:
            subprocess.Popen([str(ch), url], creationflags=0x08000000)
            return "chrome"
        except OSError:
            pass
    webbrowser.open(url)
    return "default"

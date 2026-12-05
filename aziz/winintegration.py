"""Make Windows open magnet: links and .torrent files with Aziz (current user only, no admin needed)."""

from __future__ import annotations

import sys
from pathlib import Path


def supported() -> bool:
    return sys.platform == "win32"


def _installed_exe() -> bool:
    """True when running as the installed AzizDM.exe (or a PyInstaller build)."""
    return getattr(sys, "frozen", False) or Path(sys.executable).name.lower() == "azizdm.exe"


def _command() -> str:
    if _installed_exe():
        return f'"{sys.executable}" "%1"'
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{pyw if pyw.exists() else exe}" "{main}" "%1"'


def _icon() -> str:
    if _installed_exe():
        return f'"{sys.executable}",0'
    return str(Path(__file__).resolve().parent.parent / "assets" / "aziz.ico")


def register() -> None:
    import ctypes
    import winreg

    cmd, icon = _command(), _icon()

    def put(path: str, values: dict[str, str]) -> None:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Classes" + "\\" + path) as k:
            for name, value in values.items():
                winreg.SetValueEx(k, name or None, 0, winreg.REG_SZ, value)

    # magnet: links
    put("magnet", {"": "URL:Magnet link", "URL Protocol": ""})
    put(r"magnet\DefaultIcon", {"": icon})
    put(r"magnet\shell\open\command", {"": cmd})
    # .torrent files
    put("AzizDM.torrent", {"": "Torrent file"})
    put(r"AzizDM.torrent\DefaultIcon", {"": icon})
    put(r"AzizDM.torrent\shell\open\command", {"": cmd})
    put(".torrent", {"": "AzizDM.torrent", "Content Type": "application/x-bittorrent"})
    put(r".torrent\OpenWithProgids", {"AzizDM.torrent": ""})
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # refresh Explorer

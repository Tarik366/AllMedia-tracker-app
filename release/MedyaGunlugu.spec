# -*- mode: python ; coding: utf-8 -*-
"""Medya Günlüğü — PyInstaller Paketleme Spesifikasyonu (Windows 64-bit, Sıfır Python Gereksinimi)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT_DIR = Path(SPECPATH).resolve().parent
ICON_PATH = Path(SPECPATH).resolve() / "MedyaGunlugu.ico"

datas = [
    (str(ROOT_DIR / "static"), "static"),
    (str(ROOT_DIR / "plugins"), "plugins"),
]
binaries = []
hiddenimports = [
    "widget",
    "backend",
    "backend.config",
    "backend.db",
    "backend.logger",
    "backend.browsers",
    "backend.launcher",
    "backend.media_utils",
    "backend.router",
    "backend.services.backup",
    "backend.services.calendar",
    "backend.services.cloud_backup",
    "backend.services.dramas",
    "backend.services.episodes",
    "backend.services.hltb",
    "backend.services.mal_sync",
    "backend.services.plugins",
    "backend.services.search",
    "sqlite3",
    "xml.etree.ElementTree",
    "logging.handlers",
]

for pkg in ("webview", "clr_loader", "pythonnet", "bottle", "proxy_tools"):
    try:
        p_datas, p_bins, p_hidden = collect_all(pkg)
        datas += p_datas
        binaries += p_bins
        hiddenimports += p_hidden
    except Exception:
        pass

a = Analysis(
    [str(ROOT_DIR / "app.py")],
    pathex=[str(ROOT_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MedyaGunlugu",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MedyaGunlugu",
)

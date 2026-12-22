# -*- mode: python ; coding: utf-8 -*-
datas = [
    ("ui", "ui"),
    ("assets", "assets"),
    ("models", "models"),
    ("update_config.json", "."),
]
binaries = []
from PyInstaller.utils.hooks import collect_submodules
hiddenimports = ["keyring.backends.Windows", "qrcode.image.pil"] + collect_submodules("yandex_music") + collect_submodules("PySide6.QtMultimedia")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy", "pytest"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AliceControl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/alice-control.ico",
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="AliceControl")

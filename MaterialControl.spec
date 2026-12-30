# -*- mode: python ; coding: utf-8 -*-
# Сборка одного .exe:  pyinstaller --noconfirm --clean MaterialControl.spec
import os

a = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
    binaries=[],
    datas=[],
    hiddenimports=[],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtOpenGL", "PySide6.QtSql", "PySide6.QtTest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MaterialControl",
    console=False,
    upx=False,                # UPX повышает число ложных срабатываний антивирусов
    uac_admin=True,
    manifest="app.manifest",
    version="version_info.txt",
    icon="app.ico" if os.path.exists(os.path.join(SPECPATH, "app.ico")) else None,
)

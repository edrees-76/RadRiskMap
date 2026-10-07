# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['gui_entry.py'],
    pathex=['.'],
    binaries=[],
    datas=[('D:/gis/RadRiskMap/radriskmap/gui/assets', 'radriskmap/gui/assets'), ('D:/gis/RadRiskMap/radriskmap/geo/data', 'radriskmap/geo/data'), ('D:/gis/RadRiskMap/radriskmap/core/data', 'radriskmap/core/data'), ('D:/gis/RadRiskMap/docs/RadRiskMap_User_Manual_AR.pdf', 'docs'), ('D:/gis/RadRiskMap/docs/RadRiskMap_User_Manual_EN.pdf', 'docs')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'tkinter', 'scipy', 'charset_normalizer', 'tifffile', 'imagecodecs', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.Qt3DCore', 'PySide6.QtQuick', 'PySide6.QtQml'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='RadRiskMap',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='D:/gis/RadRiskMap/build_exe/version_gui.txt',
    icon=['D:/gis/RadRiskMap/radriskmap/gui/assets/radriskmap.ico'],
)

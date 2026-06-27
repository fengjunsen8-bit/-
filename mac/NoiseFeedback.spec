# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for macOS NoiseFeedback .app bundle"""

a = Analysis(
    ["src/noise_feedback_app.py"],
    pathex=[],
    binaries=[],
    datas=[("alert.wav", ".")],
    hiddenimports=["scipy._lib", "scipy.io._wavfile"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter.test", "unittest", "pdb", "distutils", "setuptools"],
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
    name="NoiseFeedback",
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
)

app = BUNDLE(
    exe,
    a.binaries,
    a.datas,
    [],
    name="NoiseFeedback.app",
    icon=None,
    bundle_identifier="com.noisefeedback.app",
    info_plist="./Info.plist",
)

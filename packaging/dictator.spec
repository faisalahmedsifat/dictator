# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for packaging Dictator as a native desktop app on Linux, macOS, and Windows.

Build command:
    pyinstaller --clean packaging/dictator.spec
"""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = Path(SPECPATH).resolve().parent
ENTRY = ROOT / "dictate.py"

datas = []
binaries = []
hiddenimports = [
    "dictator",
    "dictator.app",
    "dictator.cli",
    "dictator.config",
    "dictator.devices",
    "dictator.audio",
    "dictator.transcriber",
    "dictator.inject",
    "dictator.context",
    "dictator.agent",
    "dictator.service",
    "dictator.settings_app",
    "dictator.wake_listener",
    "dictator.ui",
    "dictator.ui.monitor",
    "dictator.ui.main_panel",
    "dictator.ui.log_panel",
    "dictator.ui.widgets",
    "dictator.ui.theme",
    "dictator.ui.icons",
    "dictator.ui.markdown",
    "PySide6.QtSvg",
    "PySide6.QtXml",
]

for pkg in ("moonshine_voice", "onnx_asr", "faster_whisper", "ctranslate2", "sounddevice", "onnxruntime"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

if sys.platform.startswith("linux"):
    hiddenimports += ["pulsectl", "pynput.keyboard._xorg", "pynput.mouse._xorg"]
elif sys.platform == "darwin":
    hiddenimports += ["pynput.keyboard._darwin", "pynput.mouse._darwin"]
elif sys.platform == "win32":
    hiddenimports += ["pynput.keyboard._win32", "pynput.mouse._win32"]

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Dictator" if sys.platform != "linux" else "dictator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # Windowed desktop app with system tray & embedded Settings
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Dictator",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Dictator.app",
        bundle_identifier="com.dictator.app",
        info_plist={
            "CFBundleDisplayName": "Dictator",
            "CFBundleShortVersionString": "2.1.0",
            "LSUIElement": True,  # Menu bar app without cluttering Dock
            "NSMicrophoneUsageDescription": "Dictator uses your microphone for 100% local offline speech-to-text dictation.",
            "NSAppleEventsUsageDescription": "Dictator needs permission to detect the active app and paste dictated text.",
        },
    )

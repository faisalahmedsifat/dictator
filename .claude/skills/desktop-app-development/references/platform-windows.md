# Windows specifics

## Paths and app data
Use `pathlib.Path` everywhere — never hand-build paths with `\\`. For per-user app data, use `%APPDATA%` (roaming) or `%LOCALAPPDATA%` (local, don't sync across machines — usually the right choice for caches):

```python
import os
from pathlib import Path

app_data = Path(os.environ["LOCALAPPDATA"]) / "YourAppName"
app_data.mkdir(parents=True, exist_ok=True)
```

`QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)` is a Qt-native cross-platform alternative and is usually preferable if you're already importing Qt — it resolves to the correct location on all three OSes without branching code.

## High-DPI scaling
Windows commonly runs at 125–200% scaling. PyQt6/PySide6 handle this automatically by default in recent Qt versions, but verify `Qt.AA_EnableHighDpiScaling` behavior for your Qt version, and always use vector icons (SVG) or provide multiple raster resolutions — a single low-res PNG will look blurry on scaled displays.

## Subprocess launching
Launching a subprocess from a GUI app on Windows can pop up a console window. Suppress it:

```python
import subprocess
subprocess.run(cmd, creationflags=subprocess.CREATE_NO_WINDOW)
```

## Taskbar grouping / icon
Without an explicit AppUserModelID, Windows may group your app under the Python interpreter's icon in the taskbar instead of your own. Set it early at startup:

```python
import ctypes
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("YourCompany.YourApp.1")
```

## Packaging notes (see also packaging-distribution.md)
- PyInstaller-built exes commonly trigger antivirus/SmartScreen false positives, especially unsigned ones. Code-signing (an EV certificate ideally) meaningfully reduces this.
- Prefer building on the actual target Windows version when possible — cross-compiling from Linux/Mac is fragile for GUI apps with native dependencies.

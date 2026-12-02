# Linux specifics

## Paths and app data — follow the XDG Base Directory spec
Don't hardcode `~/.config` or `~/.cache` directly — respect the environment variables when set, falling back to the spec's defaults:

```python
import os
from pathlib import Path

config_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "yourappname"
cache_dir = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "yourappname"
data_dir = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "yourappname"
```
`QStandardPaths` also resolves these correctly on Linux and is the least error-prone option if Qt is already imported.

## Desktop integration
A proper Linux install should ship a `.desktop` file (so the app shows in application launchers with a name/icon, not just as a raw binary) and an icon following the freedesktop icon theme spec:

```
[Desktop Entry]
Type=Application
Name=Your App
Exec=/usr/bin/yourapp
Icon=yourapp
Categories=Utility;
```

## X11 vs Wayland
Linux desktop environments run on either X11 or Wayland (often the same distro supports both, chosen at login). Things that differ:
- **Global window positioning/geometry**: Wayland deliberately restricts apps from setting their own absolute screen position for security reasons — code that does `window.move(x, y)` may silently no-op under Wayland even though it works under X11. Don't rely on absolute positioning for anything functionally important.
- **Screenshots/screen capture**: work differently and often need portal-based APIs (`xdg-desktop-portal`) under Wayland vs. direct X11 calls.
- If the app must behave identically, test under both, or force XWayland compatibility mode and document that as a known constraint rather than silently shipping something that only half-works on Wayland.

## Packaging variance
Unlike Windows/macOS, there's no single dominant Linux distribution format — pick based on the target audience:
- **AppImage**: single portable file, no install step, good default for "just works everywhere" distribution.
- **Flatpak**: sandboxed, good for wider discoverability (Flathub) but adds sandboxing constraints similar to macOS's App Store sandbox — confirm file/network access needs before assuming Flatpak is a drop-in packaging choice.
- **.deb / .rpm**: expected by users of Debian/Ubuntu or Fedora/RHEL-family distros respectively if you want "install via the system package manager" — more setup work, less portable across distro families than AppImage.

If distribution method is still undecided, AppImage is usually the lowest-friction starting point for a new app; revisit packaging-distribution.md once a target audience/install experience is chosen.

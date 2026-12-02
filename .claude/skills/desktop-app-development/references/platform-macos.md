# macOS specifics

## The main-thread rule is stricter here
Cocoa (which Qt's macOS backend sits on top of) enforces that essentially all UI work happens on the main thread more strictly than Windows/Linux — violations are more likely to hard-crash rather than just misbehave. Treat the "never touch a QWidget off the main thread" rule in SKILL.md as non-negotiable on macOS specifically; bugs that are merely "flaky" on Windows can be a guaranteed crash on Mac.

## Paths and app data
```python
from pathlib import Path

app_support = Path.home() / "Library" / "Application Support" / "YourAppName"
app_support.mkdir(parents=True, exist_ok=True)
```
Use `~/Library/Application Support/` for app data, `~/Library/Caches/` for caches, `~/Library/Logs/` for logs — macOS users and some system tools expect this convention. As on Windows, `QStandardPaths` resolves these correctly without branching.

## App bundles
A distributed Mac app should be a proper `.app` bundle (`Contents/MacOS`, `Contents/Resources`, `Contents/Info.plist`), not a bare executable — PyInstaller's `--windowed` mode produces this automatically. `Info.plist` needs at minimum `CFBundleIdentifier`, `CFBundleName`, and `CFBundleIconFile`; skipping this leads to a generic terminal-style icon and no proper dock/menu bar identity.

## Notarization and Gatekeeper
Since macOS Catalina, unsigned/unnotarized apps are blocked or heavily warned-against by Gatekeeper on first launch. Shipping outside the App Store realistically requires: an Apple Developer account, a signing certificate, `codesign`, and `notarytool` submission. Budget real time for this the first time you set it up — it's the most friction-heavy part of Mac distribution and worth flagging to the user early rather than discovering it at ship time.

## Retina / scaling
Provide `@2x` (and ideally `@3x`) image assets — Qt on macOS picks the right resolution automatically if the naming convention is followed (`icon.png` + `icon@2x.png`).

## Sandboxing / entitlements
If distributing via the Mac App Store (not just notarized outside it), the app runs sandboxed and needs an entitlements file declaring what it can access (network, files outside its container, camera/mic, etc.). This is a materially different, stricter path than notarized-outside-the-store distribution — confirm which one applies before writing filesystem/network access code, since sandboxed file access requires security-scoped bookmarks for anything outside the app's container.

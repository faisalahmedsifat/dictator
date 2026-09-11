# Packaging & distribution decision tree

Distribution method wasn't locked in when this skill was written — use this as a decision framework, and deepen whichever branch actually gets chosen.

## Step 1: single portable executable, or native per-OS installer?

**Single exe/binary (PyInstaller or Nuitka)** — simplest to build and ship, no install step for the user.
- `PyInstaller`: mature, huge community, `--windowed --onefile` for a GUI single-file build. Downsides: larger startup time for `--onefile` (self-extracts to a temp dir each launch — `--onedir` avoids this at the cost of a folder instead of one file), and higher antivirus false-positive rate on Windows.
- `Nuitka`: compiles to C, generally faster startup and smaller false-positive rate than PyInstaller, but longer build times and a less battle-tested ecosystem for complex Qt apps. Worth trying if PyInstaller's Windows AV false positives become a real problem.

**Native installers** — more setup work, but expected UX for users used to "install this app properly":
- Windows: Inno Setup or WiX, wrapping a PyInstaller/Nuitka build, producing a signed `.exe`/`.msi` installer.
- macOS: `.dmg` (via `create-dmg` or `dmgbuild`) wrapping a notarized `.app` bundle.
- Linux: pick per `platform-linux.md` — AppImage needs no true "installer," `.deb`/`.rpm` need a build pipeline (`fpm` is a common shortcut for generating both from one spec), Flatpak needs a manifest and (for wide distribution) a Flathub submission.

Default recommendation if there's no strong reason otherwise: start with single-exe builds (PyInstaller `--onedir` for faster startup) for development and internal testing, move to signed native installers once close to a public release — don't invest in signing/notarization infrastructure before the app is stable, since certificates and notarization have to be maintained per release.

## Step 2: per-OS build pipeline
GUI apps with native dependencies (Qt, any C-extension libs) generally **cannot** be cross-compiled reliably — build on the actual target OS. If shipping all three platforms, this means either three physical/VM build environments, or CI with a build matrix (GitHub Actions `windows-latest`/`macos-latest`/`ubuntu-latest` runners is the common approach) producing three artifacts from one pipeline run.

## Step 3: signing (don't skip for anything beyond internal/dev builds)
- Windows: code-signing certificate (EV certs get better SmartScreen reputation faster than standard OV certs). Unsigned Windows builds should be expected to trigger SmartScreen warnings.
- macOS: Apple Developer Program membership, `codesign` + `notarytool` submission — required for a smooth Gatekeeper experience outside the App Store. See `platform-macos.md` for what this actually involves.
- Linux: no OS-level code signing gatekeeper exists in the same sense; Flatpak/Flathub has its own review process instead.

## Step 4: updates
Decide early whether the app needs an in-app auto-updater (common libraries: `PyUpdater`, or a bespoke "check a version endpoint, download and swap the exe" flow) vs. relying on users manually re-downloading, or a platform's own update mechanism (Flatpak/App Store handle this for you). Retrofitting auto-update after users already have the app installed is more work than designing for it from the first release.

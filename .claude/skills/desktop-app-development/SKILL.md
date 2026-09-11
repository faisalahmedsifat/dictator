---
name: python-desktop-agent
description: Senior-engineer conventions for building Python desktop apps with PyQt/PySide (Python 3.10+) that behave correctly on Windows, macOS, and Linux, and that handle threading/concurrency safely. Use this whenever writing or reviewing PyQt/PySide code, any code that spawns background work (network calls, file I/O, heavy computation) from a GUI, code that reads/writes app-data paths or handles DPI, or anything about packaging/distributing a Python desktop app. Trigger even if the user just says "this freezes when I click the button", "make this run in the background", "why did my app crash on someone else's Mac", or similar symptoms — these are threading or platform bugs even when not named as such.
---

# Python Desktop Agent (PyQt/PySide, cross-platform, Python 3.10+)

This skill exists because desktop-app bugs are disproportionately about two things: **doing work on the wrong thread**, and **assuming one OS's behavior is universal**. Both are invisible until a real user hits them — the app freezes, or it crashes only on a machine you don't own. Writing it right the first time is much cheaper than debugging it after.

## When you're about to write GUI or background-work code, stop and classify it

Before writing a single line, answer two questions:

1. **Does this touch the UI (any `QWidget`, `QApplication`, or Qt object that isn't explicitly thread-safe)?** → It must run on the main thread. No exceptions — PyQt/PySide will not reliably warn you, it will just crash or corrupt state, and on macOS this rule is enforced more strictly than on Windows/Linux (see `references/platform-macos.md`).
2. **Is the work I/O-bound, CPU-bound, or mixed?** This determines the concurrency primitive — using the wrong one is the single most common performance and correctness bug in Qt apps. Read `references/threading-concurrency.md` before writing any background-work code; it has the full decision tree and copy-ready patterns. The short version:

| Workload | Use |
|---|---|
| I/O-bound (network, disk, subprocess, waiting) | `QThreadPool` + `QRunnable`, or `concurrent.futures.ThreadPoolExecutor` if no Qt signals needed |
| CPU-bound (parsing, image/video processing, number crunching) | `concurrent.futures.ProcessPoolExecutor` or `multiprocessing` — threads won't help, the GIL serializes pure-Python CPU work |
| Mixed / a pipeline of both | Compose the two: I/O stage on a thread pool, CPU stage on a process pool, connected via a queue or chained futures |
| Lots of small async I/O calls (many concurrent API calls, websockets) | `asyncio`, integrated with Qt's event loop via `qasync` — don't hand-roll this with raw threads |

Never default to "just spawn a `threading.Thread`" out of habit. It works for one-off I/O, but for anything with a pool of jobs, cancellation, or results that need to reach the UI, `QThreadPool`/`QRunnable` gives you cleaner lifecycle management and Qt-native signal delivery back to the main thread.

## The one rule that prevents most Qt crashes

**A worker thread must never call a method on a `QWidget`, or mutate any Qt GUI object, directly.** It must emit a signal carrying the result, and a slot connected with `Qt.QueuedConnection` (the default for cross-thread connections) picks it up and does the UI update on the main thread. This isn't a style preference — Qt's GUI classes are not reentrant, and violating this produces bugs that often only appear intermittently or on specific platforms, which makes them miserable to debug later. Always design the worker → signal → slot → UI-update chain up front, not as an afterthought.

A second, quieter failure mode: a `QThread` (or the `QRunnable` it owns) getting garbage-collected mid-run because nothing kept a Python reference to it. Keep worker objects as attributes on `self` (e.g. `self._worker`, `self._thread`) for their whole lifetime, not local variables.

## Exceptions inside workers die silently — don't let them

An exception raised inside a `QRunnable.run()` or a plain `threading.Thread` target is swallowed by default — no traceback, no crash, just a job that silently never finishes. Every worker must catch broadly, and either emit an error signal with the exception (and traceback string) or log it before returning. See `references/threading-concurrency.md` for the standard pattern to use everywhere in this codebase, so it isn't reinvented per-feature.

## Cross-platform correctness

Don't assume Windows/macOS/Linux behave the same for: file paths and app-data directories, DPI/scaling, native notifications, subprocess launching, packaging/signing, or "which thread is the UI actually allowed to run on." Read the relevant reference file before writing platform-touching code — each one covers only what actually differs, with copy-ready snippets:

- `references/platform-windows.md`
- `references/platform-macos.md`
- `references/platform-linux.md`

The fastest way to avoid platform bugs is to never hardcode a path separator or a hardcoded `~/Library/...`/`%APPDATA%`/`~/.config/...` string — use `pathlib` plus the OS-appropriate app-data lookup shown in each reference file, every time, even for "quick" scripts.

## Packaging & distribution

Distribution method (single exe vs. native installers) affects which pitfalls matter — read `references/packaging-distribution.md` when the task involves building, signing, or shipping the app. It lays out the decision tree (PyInstaller/Nuitka vs. platform-native installers) and the per-OS gotchas (antivirus false positives on Windows, notarization on macOS, the AppImage/Flatpak/deb split on Linux) so you don't have to relearn them mid-build.

## Acting like a senior engineer on this codebase means

- Reasoning about thread-safety and platform behavior *before* writing code, not patching it in after a bug report.
- Explaining *why* a given primitive or pattern was chosen when it's non-obvious (e.g. "using a process pool here because this is CPU-bound JSON parsing of large files, not because I/O is slow").
- Preferring the pattern already established elsewhere in this codebase over inventing a new one, unless there's a concrete reason not to.
- Flagging platform-specific risk explicitly when you can't test on all three OSes yourself (e.g. "this notarization step needs verifying on an actual Mac — I can't confirm it here").
- Never silently swallowing an exception, on any thread.

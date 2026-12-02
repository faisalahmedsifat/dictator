# Threading & Concurrency (PyQt/PySide, Python 3.10+)

Read this before writing any background-work code. It covers the decision tree from SKILL.md in depth, with copy-ready patterns.

## Why the GIL matters for the choice of primitive

Python's GIL means only one thread executes Python bytecode at a time. Threads still help for I/O-bound work because the GIL is released during blocking I/O calls (socket reads, file reads, `time.sleep`, most C-extension I/O). It does **not** help for CPU-bound pure-Python work (parsing, hashing, image processing in pure Python, numeric loops without a C-releasing library) — those need separate processes (`multiprocessing`/`ProcessPoolExecutor`) to actually use multiple cores. Libraries that release the GIL internally (numpy, many C extensions) are an exception — CPU-bound numpy work can sometimes benefit from threads, but don't assume this without checking the specific library.

## Pattern: QRunnable + QThreadPool (the default for Qt-native background work)

This is the right default when the worker needs to report progress/results back to the UI and you want Qt to manage the pool for you.

```python
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
import traceback

class WorkerSignals(QObject):
    finished = Signal()
    error = Signal(str)       # pass str(exception) + traceback, not the exception object
    result = Signal(object)
    progress = Signal(int)

class Worker(QRunnable):
    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

    @Slot()
    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception:
            self.signals.error.emit(traceback.format_exc())
        else:
            self.signals.result.emit(result)
        finally:
            self.signals.finished.emit()
```

Usage from the main thread:

```python
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.pool = QThreadPool.globalInstance()
        self._workers = []  # keep references alive until finished

    def start_job(self):
        worker = Worker(fetch_data, url)
        worker.signals.result.connect(self._on_result)
        worker.signals.error.connect(self._on_error)
        worker.signals.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        self.pool.start(worker)

    def _on_result(self, data):
        self.list_widget.addItem(data)   # safe — runs on the main thread via the signal

    def _on_error(self, tb_str):
        logging.error(tb_str)
```

Never call `self.list_widget.addItem(...)` from inside `Worker.run()` — that's the exact violation SKILL.md warns about. Everything crosses back to the main thread through a signal.

## Pattern: QThread (only when you need a persistent, long-lived worker object)

Prefer `QThreadPool`/`QRunnable` for discrete jobs. Reach for `QThread` when you need a worker that lives for the app's lifetime and processes an ongoing stream of work (e.g. a serial-port reader, a websocket listener). Subclass `QObject` and `moveToThread()`, don't subclass `QThread` and override `run()` — the `moveToThread` pattern keeps the worker's signals/slots on the correct thread affinity and is the pattern Qt's own docs recommend.

```python
class SerialReader(QObject):
    line_received = Signal(str)
    finished = Signal()

    def __init__(self, port):
        super().__init__()
        self.port = port
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        while self._running:
            line = self.port.readline()
            if line:
                self.line_received.emit(line)
        self.finished.emit()

thread = QThread()
reader = SerialReader(port)
reader.moveToThread(thread)
thread.started.connect(reader.run)
reader.finished.connect(thread.quit)
thread.start()
```

Keep `thread` and `reader` as attributes on the owning object — if they go out of scope, Python may garbage-collect them mid-run, which silently kills the worker or crashes.

## Pattern: ProcessPoolExecutor for CPU-bound work

```python
from concurrent.futures import ProcessPoolExecutor, Future

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.executor = ProcessPoolExecutor(max_workers=os.cpu_count())

    def start_cpu_job(self, path):
        future = self.executor.submit(process_large_file, path)
        future.add_done_callback(self._on_cpu_job_done)  # NOTE: runs on a executor thread, not main thread

    def _on_cpu_job_done(self, future: Future):
        # add_done_callback fires off the main thread — marshal back via a signal, don't touch widgets here
        try:
            result = future.result()
        except Exception:
            self._error_signal.emit(traceback.format_exc())
            return
        self._result_signal.emit(result)
```

Constraints that matter in practice:
- Arguments and return values must be **picklable** — no passing `QWidget`s, open file handles, lambdas, or Qt objects into or out of a process pool worker.
- `add_done_callback` fires on an executor-internal thread, not the main thread — you still need the signal-marshaling step before touching the UI.
- Close/shutdown the executor (`self.executor.shutdown(wait=False, cancel_futures=True)`) on app exit, or the process stays alive.

## Pattern: asyncio + Qt via qasync (for many concurrent I/O calls)

Raw threads get unwieldy once you have dozens of concurrent network calls, websockets, or streaming APIs. `qasync` runs an asyncio event loop integrated with Qt's, so you can `await` inside slots.

```python
import asyncio
import qasync

app = QApplication(sys.argv)
loop = qasync.QEventLoop(app)
asyncio.set_event_loop(loop)

class MainWindow(QMainWindow):
    @qasync.asyncSlot()
    async def on_fetch_clicked(self):
        try:
            data = await fetch_many(urls)  # ordinary async/await, e.g. via httpx.AsyncClient
        except Exception:
            logging.exception("fetch failed")
            return
        self.list_widget.addItems(data)  # fine here — asyncSlot still runs on the main/event thread

with loop:
    loop.run_forever()
```

Don't mix `qasync` and raw `QThreadPool` workers for the *same* subsystem — pick one concurrency model per subsystem so lifecycle/cancellation stays reasoned-about. It's fine to use `qasync` for the networking layer and `ProcessPoolExecutor` for a separate CPU-bound subsystem.

## Deadlock and shutdown pitfalls

- Never call `thread.wait()` or a blocking `future.result()` from the main thread while that worker is trying to emit a signal back to the main thread with a `Qt.BlockingQueuedConnection` — this deadlocks. Use `Qt.QueuedConnection` (the default) for cross-thread signals so the emit doesn't block the worker.
- On app close (`closeEvent` or `aboutToQuit`), explicitly stop/cancel running workers and wait for them with a timeout before exiting — don't let `QThreadPool.globalInstance()` or a `ProcessPoolExecutor` get torn down with jobs still in flight; on some platforms this hangs the process exit rather than failing loudly.
- If a worker needs to be cancellable, design that in from the start (a `threading.Event`/`self._running` flag checked in loops, or `Future.cancel()` for not-yet-started process-pool jobs — note `cancel()` cannot stop a job that's already running).

## Thread-safe data sharing

- Prefer passing data through signals/queues over sharing mutable state across threads. If shared state is unavoidable, use `threading.Lock` (not a plain variable) and keep the critical section as small as possible.
- `queue.Queue` is thread-safe and is a reasonable way to hand work items into a persistent `QThread` worker's loop.
- Don't share a single `QObject` instance's connections across threads without moving it via `moveToThread()` first — Qt tracks thread affinity per-object.

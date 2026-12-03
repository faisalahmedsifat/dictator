"""Pluggable speech-to-text engine with Silero VAD and model catalog.

Supported backends:
  - Moonshine v2 (moonshine-small, moonshine-medium): native true streaming,
    built-in VAD, keyterm boosting, ~580-950 MB RAM, <1s load.
  - NVIDIA Parakeet TDT 0.6B v2 / v3 INT8 (onnx-asr): state-of-the-art accuracy
    & punctuation, 4-5x real-time on CPU, gated by stateful Silero VAD.
  - Faster-Whisper (whisper-small.en, whisper-small, whisper-base.en):
    99+ language fallback gated by stateful Silero VAD.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Generator

import numpy as np

from .audio import TARGET_RATE, audio_queue, fetch_audio

# ---------------------------------------------------------------------------
# Model Catalog
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    engine: str  # "moonshine" | "parakeet" | "whisper"
    backend_id: str  # internal engine identifier
    languages: str
    disk_mb: int
    ram_mb: int
    speed_label: str
    accuracy_label: str
    description: str
    recommended: bool = False
    hf_repo: str = ""
    moonshine_dir_hint: str = ""


MODEL_CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="moonshine-small",
        name="Moonshine v2 Small",
        engine="moonshine",
        backend_id="SMALL_STREAMING",
        languages="English",
        disk_mb=140,
        ram_mb=580,
        speed_label="Instant streaming",
        accuracy_label="Very High",
        description="Recommended default. Native streaming with built-in VAD & custom keyterms; 0.7s startup and lightest RAM.",
        recommended=True,
        moonshine_dir_hint="small-streaming-en",
    ),
    ModelSpec(
        id="moonshine-medium",
        name="Moonshine v2 Medium",
        engine="moonshine",
        backend_id="MEDIUM_STREAMING",
        languages="English",
        disk_mb=280,
        ram_mb=950,
        speed_label="Fast streaming",
        accuracy_label="Near-Large",
        description="Higher accuracy streaming model with native keyterm boosting; still under 1 GB RAM.",
        moonshine_dir_hint="medium-streaming-en",
    ),
    ModelSpec(
        id="parakeet-tdt-0.6b-v3",
        name="Parakeet TDT 0.6B v3 (INT8)",
        engine="parakeet",
        backend_id="nemo-parakeet-tdt-0.6b-v3",
        languages="English + 25 EU langs",
        disk_mb=660,
        ram_mb=1300,
        speed_label="4-5x Real-Time",
        accuracy_label="Best Accuracy",
        description="NVIDIA FastConformer-TDT v3 INT8 + Silero VAD. Best real-world accuracy, accent robustness, and punctuation on CPU.",
        hf_repo="istupakov/parakeet-tdt-0.6b-v3-onnx",
    ),
    ModelSpec(
        id="parakeet-tdt-0.6b-v2",
        name="Parakeet TDT 0.6B v2 (INT8)",
        engine="parakeet",
        backend_id="nemo-parakeet-tdt-0.6b-v2",
        languages="English",
        disk_mb=660,
        ram_mb=1300,
        speed_label="4-5x Real-Time",
        accuracy_label="Very High (EN)",
        description="English-only NVIDIA FastConformer-TDT v2 INT8 + Silero VAD.",
        hf_repo="istupakov/parakeet-tdt-0.6b-v2-onnx",
    ),
    ModelSpec(
        id="whisper-small.en",
        name="Whisper Small EN (INT8)",
        engine="whisper",
        backend_id="small.en",
        languages="English",
        disk_mb=250,
        ram_mb=600,
        speed_label="Moderate",
        accuracy_label="High",
        description="Faster-Whisper INT8 gated by Silero VAD. Reliable fallback with prompt biasing.",
        hf_repo="Systran/faster-whisper-small.en",
    ),
    ModelSpec(
        id="whisper-small",
        name="Whisper Small Multilingual",
        engine="whisper",
        backend_id="small",
        languages="99+ languages",
        disk_mb=250,
        ram_mb=600,
        speed_label="Moderate",
        accuracy_label="High",
        description="Multilingual fallback supporting Bengali, Arabic, CJK, and 99+ languages via Silero VAD.",
        hf_repo="Systran/faster-whisper-small",
    ),
    ModelSpec(
        id="whisper-base.en",
        name="Whisper Base EN (Legacy)",
        engine="whisper",
        backend_id="base.en",
        languages="English",
        disk_mb=145,
        ram_mb=350,
        speed_label="Fast",
        accuracy_label="Basic",
        description="Ultra-light legacy Whisper model for very low-RAM setups.",
        hf_repo="Systran/faster-whisper-base.en",
    ),
)

MODEL_BY_ID: dict[str, ModelSpec] = {m.id: m for m in MODEL_CATALOG}


def get_model_spec(model_id: str) -> ModelSpec:
    if model_id in MODEL_BY_ID:
        return MODEL_BY_ID[model_id]
    # Support legacy whisper short names
    if f"whisper-{model_id}" in MODEL_BY_ID:
        return MODEL_BY_ID[f"whisper-{model_id}"]
    return MODEL_BY_ID["moonshine-small"]


def _hf_cache_dir() -> Path:
    try:
        from huggingface_hub.constants import HF_HUB_CACHE

        return Path(HF_HUB_CACHE)
    except Exception:
        return Path.home() / ".cache" / "huggingface" / "hub"


def _moonshine_cache_dir() -> Path:
    return Path.home() / ".cache" / "moonshine_voice"


def is_model_downloaded(model_id: str) -> bool:
    """Fast local check (no network) for whether a model is already cached."""
    spec = get_model_spec(model_id)
    if spec.engine == "moonshine":
        root = _moonshine_cache_dir() / "download.moonshine.ai" / "model" / spec.moonshine_dir_hint
        if not root.exists():
            return False
        # Must have encoder/decoder .ort files and tokenizer
        ort_files = list(root.rglob("*.ort"))
        tok_files = list(root.rglob("tokenizer.bin"))
        return len(ort_files) >= 2 and len(tok_files) >= 1

    if spec.hf_repo:
        repo_dir = _hf_cache_dir() / f"models--{spec.hf_repo.replace('/', '--')}" / "snapshots"
        if not repo_dir.exists():
            return False
        for snap in repo_dir.iterdir():
            if not snap.is_dir():
                continue
            if spec.engine == "parakeet":
                if any(snap.glob("*int8*.onnx")):
                    return True
            else:
                if (snap / "model.bin").exists():
                    return True
    return False


def download_model(
    model_id: str,
    on_progress: Callable[[float, str], None] | None = None,
) -> None:
    """Download and cache a model (plus Silero VAD when required)."""
    spec = get_model_spec(model_id)

    def _emit(pct: float, msg: str) -> None:
        if on_progress:
            try:
                on_progress(pct, msg)
            except Exception:
                pass

    if spec.engine == "moonshine":
        import moonshine_voice

        arch = getattr(moonshine_voice.ModelArch, spec.backend_id)
        _emit(0.05, f"Downloading {spec.name}...")

        def _cb(progress: float, status: str = "") -> None:
            _emit(max(0.05, min(0.98, float(progress))), status or f"Downloading {spec.name}...")

        moonshine_voice.get_model_for_language("en", arch, on_progress=_cb)
        _emit(1.0, f"{spec.name} ready")
        return

    if spec.engine == "parakeet":
        import onnx_asr

        _emit(0.10, "Downloading Silero VAD...")
        onnx_asr.load_vad("silero")
        _emit(0.25, f"Downloading {spec.name} (~{spec.disk_mb} MB)...")
        onnx_asr.load_model(spec.backend_id, quantization="int8")
        _emit(1.0, f"{spec.name} ready")
        return

    if spec.engine == "whisper":
        import onnx_asr
        from faster_whisper import WhisperModel

        _emit(0.10, "Downloading Silero VAD...")
        onnx_asr.load_vad("silero")
        _emit(0.25, f"Downloading {spec.name} (~{spec.disk_mb} MB)...")
        WhisperModel(spec.backend_id, device="cpu", compute_type="int8")
        _emit(1.0, f"{spec.name} ready")
        return


# ---------------------------------------------------------------------------
# Stateful Streaming Silero VAD (512 samples = 32 ms per hop @ 16 kHz)
# ---------------------------------------------------------------------------


class StreamingSileroVAD:
    """Low-latency stateful Silero VAD running directly on 32 ms audio frames (<0.4 ms CPU/frame)."""

    HOP_SAMPLES = 512
    CONTEXT_SAMPLES = 64

    def __init__(self, threshold: float = 0.50, neg_threshold: float = 0.35) -> None:
        import onnx_asr

        self._vad = onnx_asr.load_vad("silero")
        self._session = self._vad._model
        self.threshold = threshold
        self.neg_threshold = neg_threshold
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(self.CONTEXT_SAMPLES, dtype=np.float32)
        self._residual = np.zeros(0, dtype=np.float32)

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(self.CONTEXT_SAMPLES, dtype=np.float32)
        self._residual = np.zeros(0, dtype=np.float32)

    def process(self, audio_16k: np.ndarray) -> list[tuple[np.ndarray, float]]:
        """Feed arbitrary-length 16 kHz float32 audio; returns list of (512-sample frame, speech_prob)."""
        flat = audio_16k.reshape(-1).astype(np.float32, copy=False)
        if len(self._residual):
            data = np.concatenate([self._residual, flat])
        else:
            data = flat

        results: list[tuple[np.ndarray, float]] = []
        offset = 0
        total = len(data)
        while offset + self.HOP_SAMPLES <= total:
            frame = data[offset : offset + self.HOP_SAMPLES]
            inp = np.concatenate([self._context, frame])[None, :]
            out, new_state = self._session.run(
                ["output", "stateN"],
                {
                    "input": inp,
                    "state": self._state,
                    "sr": np.array([TARGET_RATE], dtype=np.int64),
                },
            )
            self._state = new_state
            self._context = frame[-self.CONTEXT_SAMPLES :].copy()
            prob = float(out[0, 0])
            results.append((frame, prob))
            offset += self.HOP_SAMPLES

        self._residual = data[offset:].copy() if offset < total else np.zeros(0, dtype=np.float32)
        return results


# ---------------------------------------------------------------------------
# Post-Processing
# ---------------------------------------------------------------------------


def post_process_text(
    text: str,
    replacements: dict[str, str] | None = None,
) -> str:
    """Clean recognized text and apply spoken replacements."""
    if not text:
        return ""
    out = text.strip()
    if not out:
        return ""

    # Apply spoken replacements (longest keys first, case-insensitive whole phrase)
    if replacements:
        for phrase in sorted(replacements.keys(), key=len, reverse=True):
            if not phrase:
                continue
            rep = replacements[phrase]
            # Strip trailing punctuation attached to spoken command phrase if replacing with whitespace/newline
            pattern = r"(?i)(?<!\w)" + re.escape(phrase) + r"(?!\w)[.,]?"
            out = re.sub(pattern, rep, out)

    # Collapse accidental consecutive duplicate words (preserve newlines)
    out = re.sub(r"\b([A-Za-z]{2,})[ \t]+\1\b", r"\1", out, flags=re.IGNORECASE)
    # Normalize spaces around newlines and collapse repeated spaces
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"[ \t]*\n[ \t]*", "\n", out)
    return out.strip(" \t")


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


class BaseSTTBackend:
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec

    def configure(
        self,
        *,
        language: str = "en",
        silence_commit_ms: int = 550,
        custom_vocabulary: list[str] | None = None,
        replacements: dict[str, str] | None = None,
        emit_partials: bool = True,
    ) -> None:
        pass

    def transcribe_clip(self, audio_16k: np.ndarray) -> str:
        raise NotImplementedError

    def stream_loop(
        self,
        stream: Generator[np.ndarray, None, None],
        should_stop: Callable[[], bool],
        should_reset: Callable[[], bool],
        consume_reset: Callable[[], None],
    ) -> Generator[tuple[str | None, bool], None, None]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class MoonshineBackend(BaseSTTBackend):
    """Native streaming Moonshine v2 backend with built-in VAD & keyterm boosting."""

    def __init__(self, spec: ModelSpec) -> None:
        super().__init__(spec)
        import moonshine_voice

        self._mv = moonshine_voice
        arch = getattr(moonshine_voice.ModelArch, spec.backend_id)
        path, resolved_arch = moonshine_voice.get_model_for_language("en", arch)
        self._transcriber = moonshine_voice.Transcriber(
            path, resolved_arch, update_interval=0.25
        )
        self._replacements: dict[str, str] = {}
        self._custom_vocab: list[str] = []

    def configure(
        self,
        *,
        language: str = "en",
        silence_commit_ms: int = 550,
        custom_vocabulary: list[str] | None = None,
        replacements: dict[str, str] | None = None,
        emit_partials: bool = True,
    ) -> None:
        self._replacements = dict(replacements or {})
        vocab = [v.strip() for v in (custom_vocabulary or []) if v.strip()]
        if vocab != self._custom_vocab:
            self._custom_vocab = vocab
            try:
                self._transcriber.set_keyterms(vocab if vocab else None)
            except Exception as e:
                print(f"[STT] Moonshine set_keyterms skipped: {e}")

    def transcribe_clip(self, audio_16k: np.ndarray) -> str:
        flat = audio_16k.reshape(-1).astype(np.float32, copy=False)
        if len(flat) < 1600:
            return ""
        res = self._transcriber.transcribe_without_streaming(flat.tolist(), TARGET_RATE)
        text = " ".join(line.text.strip() for line in res.lines if line.text.strip())
        return post_process_text(text, self._replacements)

    def stream_loop(
        self,
        stream: Generator[np.ndarray, None, None],
        should_stop: Callable[[], bool],
        should_reset: Callable[[], bool],
        consume_reset: Callable[[], None],
    ) -> Generator[tuple[str | None, bool], None, None]:
        events: queue.Queue[tuple[str, bool]] = queue.Queue()
        mv = self._mv
        replacements = self._replacements

        class _Listener(mv.TranscriptEventListener):
            def on_line_text_changed(self, ev) -> None:
                txt = (ev.line.text or "").strip()
                if txt:
                    events.put((txt, False))

            def on_line_completed(self, ev) -> None:
                txt = post_process_text(ev.line.text or "", replacements)
                if txt:
                    events.put((txt, True))

        listener = _Listener()
        st = self._transcriber.create_stream(update_interval=0.25)
        st.add_listener(listener)
        st.start()
        try:
            while not should_stop():
                try:
                    chunk = next(stream)
                except StopIteration:
                    break

                if should_reset():
                    consume_reset()
                    try:
                        st.stop()
                    except Exception:
                        pass
                    while not events.empty():
                        try:
                            events.get_nowait()
                        except queue.Empty:
                            break
                    st = self._transcriber.create_stream(update_interval=0.25)
                    st.add_listener(listener)
                    st.start()
                    continue

                # Drain queued blocks so we stay completely real-time
                parts = [chunk.reshape(-1)]
                while not audio_queue.empty():
                    try:
                        parts.append(next(stream).reshape(-1))
                    except StopIteration:
                        break
                batch = np.concatenate(parts) if len(parts) > 1 else parts[0]
                st.add_audio(batch.tolist(), TARGET_RATE)

                emitted = False
                while True:
                    try:
                        txt, is_final = events.get_nowait()
                    except queue.Empty:
                        break
                    emitted = True
                    yield (txt, is_final)

                if not emitted:
                    yield (None, False)
        finally:
            try:
                st.stop()
                # Flush any final line produced on stop
                while True:
                    try:
                        txt, is_final = events.get_nowait()
                    except queue.Empty:
                        break
                    if is_final:
                        yield (txt, True)
            except Exception:
                pass
            try:
                st.close()
            except Exception:
                pass

    def close(self) -> None:
        try:
            self._transcriber.close()
        except Exception:
            pass


class VADUtteranceBackend(BaseSTTBackend):
    """Shared Silero-VAD-gated utterance engine for Parakeet TDT INT8 and Faster-Whisper.

    - Runs Silero VAD on every 32 ms frame (<0.4 ms CPU; ~0% CPU during silence).
    - Keeps a 320 ms pre-speech ring buffer so the first syllable is never clipped.
    - Commits automatically after `silence_commit_ms` of silence (or 15 s max length).
    - Emits periodic overlay previews during long utterances without lagging.
    """

    PRE_ROLL_FRAMES = 10  # 10 * 32 ms = 320 ms
    MIN_SPEECH_SAMPLES = int(0.22 * TARGET_RATE)  # ignore brief clicks/pops < 220 ms
    MAX_UTTERANCE_SAMPLES = int(15.0 * TARGET_RATE)
    PREVIEW_INTERVAL_S = 1.1

    def __init__(self, spec: ModelSpec) -> None:
        super().__init__(spec)
        self._vad = StreamingSileroVAD()
        self._language = "en"
        self._silence_commit_ms = 550
        self._custom_vocab: list[str] = []
        self._replacements: dict[str, str] = {}
        self._emit_partials = True

    def configure(
        self,
        *,
        language: str = "en",
        silence_commit_ms: int = 550,
        custom_vocabulary: list[str] | None = None,
        replacements: dict[str, str] | None = None,
        emit_partials: bool = True,
    ) -> None:
        self._language = language or "en"
        self._silence_commit_ms = max(250, min(2500, int(silence_commit_ms)))
        self._custom_vocab = [v.strip() for v in (custom_vocabulary or []) if v.strip()]
        self._replacements = dict(replacements or {})
        self._emit_partials = bool(emit_partials)

    def _recognize_raw(self, audio_16k: np.ndarray) -> str:
        raise NotImplementedError

    def transcribe_clip(self, audio_16k: np.ndarray) -> str:
        flat = audio_16k.reshape(-1).astype(np.float32, copy=False)
        if len(flat) < self.MIN_SPEECH_SAMPLES:
            return ""
        raw = self._recognize_raw(flat)
        return post_process_text(raw, self._replacements)

    def stream_loop(
        self,
        stream: Generator[np.ndarray, None, None],
        should_stop: Callable[[], bool],
        should_reset: Callable[[], bool],
        consume_reset: Callable[[], None],
    ) -> Generator[tuple[str | None, bool], None, None]:
        pre_roll: deque[np.ndarray] = deque(maxlen=self.PRE_ROLL_FRAMES)
        speech_frames: list[np.ndarray] = []
        speech_samples = 0
        in_speech = False
        silence_frames = 0
        last_preview_t = 0.0
        last_partial = ""

        self._vad.reset()

        while not should_stop():
            try:
                chunk = next(stream)
            except StopIteration:
                break

            if should_reset():
                consume_reset()
                pre_roll.clear()
                speech_frames.clear()
                speech_samples = 0
                in_speech = False
                silence_frames = 0
                last_partial = ""
                self._vad.reset()
                continue

            parts = [chunk.reshape(-1)]
            while not audio_queue.empty():
                try:
                    parts.append(next(stream).reshape(-1))
                except StopIteration:
                    break
            batch = np.concatenate(parts) if len(parts) > 1 else parts[0]

            silence_limit_frames = max(6, int(self._silence_commit_ms / 32))
            finalized_any = False

            for frame, prob in self._vad.process(batch):
                if not in_speech:
                    pre_roll.append(frame)
                    if prob >= self._vad.threshold:
                        in_speech = True
                        silence_frames = 0
                        speech_frames = list(pre_roll)
                        speech_samples = sum(len(f) for f in speech_frames)
                        last_preview_t = time.monotonic()
                        last_partial = ""
                else:
                    speech_frames.append(frame)
                    speech_samples += len(frame)
                    if prob >= self._vad.neg_threshold:
                        silence_frames = 0
                    else:
                        silence_frames += 1

                    # Commit on end-of-speech silence OR max utterance duration
                    if silence_frames >= silence_limit_frames or speech_samples >= self.MAX_UTTERANCE_SAMPLES:
                        if speech_samples >= self.MIN_SPEECH_SAMPLES:
                            wav = np.concatenate(speech_frames)
                            text = self.transcribe_clip(wav)
                            if text:
                                yield (text, True)
                                finalized_any = True
                        pre_roll.clear()
                        speech_frames.clear()
                        speech_samples = 0
                        in_speech = False
                        silence_frames = 0
                        last_partial = ""

            # Optional live preview while speaking for > 1.1 s
            if (
                in_speech
                and self._emit_partials
                and speech_samples >= int(0.8 * TARGET_RATE)
                and (time.monotonic() - last_preview_t) >= self.PREVIEW_INTERVAL_S
            ):
                last_preview_t = time.monotonic()
                wav = np.concatenate(speech_frames)
                preview = self.transcribe_clip(wav)
                if preview and preview != last_partial:
                    last_partial = preview
                    yield (preview, False)
            elif not finalized_any:
                yield (None, False)

        # Flush remaining spoken audio cleanly when user stops dictation (great for Push-to-Talk!)
        if in_speech and speech_samples >= self.MIN_SPEECH_SAMPLES:
            wav = np.concatenate(speech_frames)
            text = self.transcribe_clip(wav)
            if text:
                yield (text, True)


class ParakeetBackend(VADUtteranceBackend):
    """NVIDIA Parakeet TDT 0.6B v2 / v3 INT8 via onnx-asr + Silero VAD."""

    def __init__(self, spec: ModelSpec) -> None:
        super().__init__(spec)
        import onnx_asr

        self._model = onnx_asr.load_model(spec.backend_id, quantization="int8")

    def _recognize_raw(self, audio_16k: np.ndarray) -> str:
        res = self._model.recognize(audio_16k, sample_rate=TARGET_RATE)
        return str(res).strip() if res else ""


class WhisperBackend(VADUtteranceBackend):
    """Faster-Whisper INT8 gated by Silero VAD + custom vocabulary initial_prompt."""

    def __init__(self, spec: ModelSpec) -> None:
        super().__init__(spec)
        from faster_whisper import WhisperModel

        threads = max(2, min(4, os.cpu_count() or 4))
        self._model = WhisperModel(
            spec.backend_id,
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
        )

    def _recognize_raw(self, audio_16k: np.ndarray) -> str:
        lang = None if self._language == "auto" else self._language
        if self.spec.backend_id.endswith(".en"):
            lang = "en"
        prompt = ", ".join(self._custom_vocab) if self._custom_vocab else None
        segs, _ = self._model.transcribe(
            audio_16k,
            language=lang,
            beam_size=1,
            vad_filter=False,  # already gated by Silero VAD
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )
        return " ".join(s.text.strip() for s in segs if s.text.strip())


# ---------------------------------------------------------------------------
# Module-level Manager (thread-safe hot-reload & clean API for app.py)
# ---------------------------------------------------------------------------

_backend_lock = threading.Lock()
_backend: BaseSTTBackend | None = None
_current_model_id: str = ""
_reset_event = threading.Event()
_stop_event = threading.Event()


def force_reset() -> None:
    _reset_event.set()


def request_stop_loop() -> None:
    """Signal the currently running transcribe_loop to flush and exit promptly."""
    _stop_event.set()


def current_model_id() -> str:
    return _current_model_id


def load_model(
    model_id: str = "moonshine-small",
    *,
    language: str = "en",
    silence_commit_ms: int = 550,
    custom_vocabulary: list[str] | None = None,
    replacements: dict[str, str] | None = None,
    emit_partials: bool = True,
) -> ModelSpec:
    """Load (or swap) the active STT backend."""
    global _backend, _current_model_id

    spec = get_model_spec(model_id)
    print(f"[STT] Loading {spec.name} ({spec.id})...")
    t0 = time.perf_counter()

    if spec.engine == "moonshine":
        new_backend: BaseSTTBackend = MoonshineBackend(spec)
    elif spec.engine == "parakeet":
        new_backend = ParakeetBackend(spec)
    else:
        new_backend = WhisperBackend(spec)

    new_backend.configure(
        language=language,
        silence_commit_ms=silence_commit_ms,
        custom_vocabulary=custom_vocabulary,
        replacements=replacements,
        emit_partials=emit_partials,
    )

    with _backend_lock:
        old = _backend
        _backend = new_backend
        _current_model_id = spec.id
        if old is not None:
            old.close()

    print(f"[STT] Ready: {spec.name} loaded in {time.perf_counter() - t0:.2f}s")
    return spec


def configure_active(
    *,
    language: str = "en",
    silence_commit_ms: int = 550,
    custom_vocabulary: list[str] | None = None,
    replacements: dict[str, str] | None = None,
    emit_partials: bool = True,
) -> None:
    with _backend_lock:
        if _backend is not None:
            _backend.configure(
                language=language,
                silence_commit_ms=silence_commit_ms,
                custom_vocabulary=custom_vocabulary,
                replacements=replacements,
                emit_partials=emit_partials,
            )


def transcribe_clip(audio_16k: np.ndarray) -> str:
    """One-shot transcription of a 16 kHz float32 clip (used for Push-to-Talk & Mic Test)."""
    with _backend_lock:
        backend = _backend
    if backend is None:
        return ""
    return backend.transcribe_clip(audio_16k)


def transcribe_loop(
    stream: Generator[np.ndarray, None, None] | None = None,
    stop_check: Callable[[], bool] | None = None,
) -> Generator[tuple[str | None, bool], None, None]:
    """Yield (text, is_final) tuples from the active STT backend."""
    if stream is None:
        stream = fetch_audio()

    _stop_event.clear()
    _reset_event.clear()

    with _backend_lock:
        backend = _backend
    if backend is None:
        raise RuntimeError("STT model not loaded. Call load_model() first.")

    def _should_stop() -> bool:
        return _stop_event.is_set() or (stop_check is not None and stop_check())

    def _should_reset() -> bool:
        return _reset_event.is_set()

    def _consume_reset() -> None:
        _reset_event.clear()

    yield from backend.stream_loop(stream, _should_stop, _should_reset, _consume_reset)

"""Zero-dependency cross-platform Wake Word detection using pure ONNX Runtime.

Reimplements OpenWakeWord's exact 3-stage ONNX pipeline (melspectrogram ->
Google speech_embedding -> hey_jarvis_v0.1) using onnxruntime + numpy, which
Dictator already ships on Linux, macOS, and Windows — eliminating the broken
`openwakeword` / `tflite-runtime` dependency on Python 3.12+.

The 3 tiny official OpenWakeWord ONNX files (~3.8 MB total, Apache-2.0) are
cached automatically in `DATA_DIR / "models"` on first enable.
"""
from __future__ import annotations

import os
from collections import deque
from pathlib import Path

import numpy as np
import onnxruntime as ort
import requests

from .config import DATA_DIR

SAMPLE_RATE = 16000
DETECTION_THRESHOLD = 0.6

_OWW_BASE_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
_REQUIRED_MODELS: dict[str, str] = {
    "melspectrogram.onnx": f"{_OWW_BASE_URL}/melspectrogram.onnx",
    "embedding_model.onnx": f"{_OWW_BASE_URL}/embedding_model.onnx",
    "hey_jarvis_v0.1.onnx": f"{_OWW_BASE_URL}/hey_jarvis_v0.1.onnx",
}


def _models_dir() -> Path:
    d = DATA_DIR / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ensure_onnx_file(filename: str, url: str) -> Path:
    """Return local path to ONNX file, downloading atomically if missing."""
    local = _models_dir() / filename
    if local.is_file() and local.stat().st_size > 1024:
        return local

    # Also check legacy repo models/ dir if present
    repo_candidate = Path(__file__).resolve().parent.parent / "models" / filename
    if repo_candidate.is_file() and repo_candidate.stat().st_size > 1024:
        return repo_candidate

    print(f"[Wake] Downloading {filename}...")
    tmp = local.with_suffix(".onnx.tmp")
    resp = requests.get(url, stream=True, timeout=30)
    resp.raise_for_status()
    with open(tmp, "wb") as f:
        for chunk in resp.iter_content(chunk_size=65536):
            if chunk:
                f.write(chunk)
    os.replace(tmp, local)
    return local


def _make_session(path: Path) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    return ort.InferenceSession(
        str(path),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )


class WakeWordListener:
    """Streaming 'Hey Jarvis' wake word detector powered purely by onnxruntime."""

    def __init__(self, models: list[str] | None = None, threshold: float = DETECTION_THRESHOLD):
        mel_path = _ensure_onnx_file("melspectrogram.onnx", _REQUIRED_MODELS["melspectrogram.onnx"])
        emb_path = _ensure_onnx_file("embedding_model.onnx", _REQUIRED_MODELS["embedding_model.onnx"])

        wake_paths: list[tuple[str, Path]] = []
        if models:
            for m in models:
                p = Path(m)
                if p.is_file():
                    wake_paths.append((p.stem, p))
        if not wake_paths:
            jarvis_path = _ensure_onnx_file(
                "hey_jarvis_v0.1.onnx", _REQUIRED_MODELS["hey_jarvis_v0.1.onnx"]
            )
            wake_paths.append(("hey_jarvis_v0.1", jarvis_path))

        print(f"[Wake] Loading ONNX wake models: {[name for name, _ in wake_paths]}")
        self._mel_sess = _make_session(mel_path)
        self._mel_in = self._mel_sess.get_inputs()[0].name

        self._emb_sess = _make_session(emb_path)
        self._emb_in = self._emb_sess.get_inputs()[0].name

        self._wake_sessions: list[tuple[str, ort.InferenceSession, str, int]] = []
        for name, path in wake_paths:
            sess = _make_session(path)
            inp = sess.get_inputs()[0]
            # Input shape is typically [batch, n_frames (16), embedding_dim (96)]
            n_frames = int(inp.shape[1]) if len(inp.shape) >= 2 and isinstance(inp.shape[1], int) else 16
            self._wake_sessions.append((name, sess, inp.name, n_frames))

        self.threshold = float(threshold)
        self._mel_max_len = 10 * 97
        self._feat_max_len = 120
        self._raw_buf: deque[int] = deque(maxlen=SAMPLE_RATE * 10)
        self._mel_buf = np.ones((76, 32), dtype=np.float32)
        self._accumulated_samples = 0
        self._remainder = np.empty(0, dtype=np.int16)
        self._feat_buf = self._initial_feature_buffer()

    def _run_melspec(self, pcm_int16: np.ndarray) -> np.ndarray:
        x = pcm_int16.astype(np.float32)
        if x.ndim == 1:
            x = x[None, :]
        out = self._mel_sess.run(None, {self._mel_in: x})[0]
        spec = np.squeeze(out)
        if spec.ndim == 1:
            spec = spec[None, :]
        return (spec / 10.0 + 2.0).astype(np.float32)

    def _run_embedding(self, mel_windows: np.ndarray) -> np.ndarray:
        out = self._emb_sess.run(None, {self._emb_in: mel_windows.astype(np.float32)})[0]
        res = np.squeeze(out)
        if res.ndim == 1:
            res = res[None, :]
        return res.astype(np.float32)

    def _initial_feature_buffer(self) -> np.ndarray:
        rng = np.random.default_rng(42)
        noise = rng.integers(-1000, 1000, size=SAMPLE_RATE * 4, dtype=np.int16)
        spec = self._run_melspec(noise)
        windows = [spec[i : i + 76] for i in range(0, spec.shape[0], 8) if spec[i : i + 76].shape[0] == 76]
        batch = np.expand_dims(np.asarray(windows, dtype=np.float32), axis=-1)
        return self._run_embedding(batch)

    def _streaming_features(self, pcm_int16: np.ndarray) -> int:
        processed = 0
        x = pcm_int16
        if self._remainder.shape[0] != 0:
            x = np.concatenate((self._remainder, x))
            self._remainder = np.empty(0, dtype=np.int16)

        if self._accumulated_samples + x.shape[0] >= 1280:
            rem = (self._accumulated_samples + x.shape[0]) % 1280
            if rem != 0:
                even = x[:-rem]
                self._raw_buf.extend(even.tolist())
                self._accumulated_samples += len(even)
                self._remainder = x[-rem:]
            else:
                self._raw_buf.extend(x.tolist())
                self._accumulated_samples += x.shape[0]
        else:
            self._accumulated_samples += x.shape[0]
            self._raw_buf.extend(x.tolist())

        if self._accumulated_samples >= 1280 and self._accumulated_samples % 1280 == 0:
            if len(self._raw_buf) >= 400:
                tail = np.asarray(list(self._raw_buf)[-self._accumulated_samples - 480 :], dtype=np.int16)
                spec = self._run_melspec(tail)
                self._mel_buf = np.vstack((self._mel_buf, spec))
                if self._mel_buf.shape[0] > self._mel_max_len:
                    self._mel_buf = self._mel_buf[-self._mel_max_len :, :]

                n_steps = self._accumulated_samples // 1280
                for i in range(n_steps - 1, -1, -1):
                    ndx = -8 * i
                    end = ndx if ndx != 0 else len(self._mel_buf)
                    win = self._mel_buf[end - 76 : end]
                    if win.shape[0] == 76:
                        emb = self._run_embedding(win[None, :, :, None])
                        self._feat_buf = np.vstack((self._feat_buf, emb))

            processed = self._accumulated_samples
            self._accumulated_samples = 0

        if self._feat_buf.shape[0] > self._feat_max_len:
            self._feat_buf = self._feat_buf[-self._feat_max_len :, :]

        return processed

    def process_chunk(self, chunk: np.ndarray) -> str | None:
        """Process a float32 16 kHz audio chunk. Returns detected wake word name or None."""
        flat = np.clip(chunk, -1.0, 1.0).reshape(-1)
        pcm = (flat * 32767.0).astype(np.int16)
        processed = self._streaming_features(pcm)
        if processed < 1280:
            return None

        for name, sess, inp_name, n_frames in self._wake_sessions:
            if self._feat_buf.shape[0] < n_frames:
                continue
            feats = self._feat_buf[-n_frames:, :][None, :, :].astype(np.float32)
            score = float(np.squeeze(sess.run(None, {inp_name: feats})[0]))
            if score > self.threshold:
                self.reset()
                return name

        return None

    def reset(self) -> None:
        self._raw_buf.clear()
        self._mel_buf = np.ones((76, 32), dtype=np.float32)
        self._accumulated_samples = 0
        self._remainder = np.empty(0, dtype=np.int16)
        self._feat_buf = self._initial_feature_buffer()

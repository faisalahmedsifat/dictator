"""Wake word detection using OpenWakeWord (ONNX)."""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from .config import DATA_DIR

logging.getLogger("openwakeword").setLevel(logging.ERROR)

SAMPLE_RATE = 16000
DETECTION_THRESHOLD = 0.6


def _resolve_default_wake_model() -> str | None:
    """Locate hey_jarvis_v0.1.onnx across user data dir, repo dir, or openwakeword package."""
    candidates = [
        DATA_DIR / "models" / "hey_jarvis_v0.1.onnx",
        Path(__file__).resolve().parent.parent / "models" / "hey_jarvis_v0.1.onnx",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)

    try:
        import openwakeword

        for p in openwakeword.get_pretrained_model_paths():
            if "hey_jarvis" in p and Path(p).is_file():
                return p
    except Exception:
        pass
    return None


class WakeWordListener:
    def __init__(self, models: list[str] | None = None, threshold: float = DETECTION_THRESHOLD):
        from openwakeword.model import Model

        if models is None:
            found = _resolve_default_wake_model()
            if found:
                models = [found]
            else:
                models = ["hey_jarvis_v0.1"]

        print(f"[Wake] Loading models: {models}")
        self.model = Model(wakeword_models=models)
        self.threshold = threshold

    def process_chunk(self, chunk: np.ndarray) -> str | None:
        """Process a float32 16 kHz audio chunk. Returns detected wake word name or None."""
        chunk = np.clip(chunk, -1.0, 1.0).flatten()
        data = (chunk * 32768).astype(np.int16)

        self.model.predict(data)

        for mdl_name in self.model.prediction_buffer:
            score = self.model.prediction_buffer[mdl_name][-1]
            if score > self.threshold:
                self.model.reset()
                return mdl_name

        return None

    def reset(self) -> None:
        self.model.reset()

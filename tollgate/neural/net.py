"""Tollgate's own small neural network: a two-layer perceptron with ~2 000 weights (a few kilobytes).

For each candidate phrase of a sentence it gives
  * a score: how likely a person who writes questions would ask about this phrase (trained on SQuAD, where people
    wrote questions about Wikipedia paragraphs and marked the answer in the text);
  * the kind of answer: a thing, a person, a time, a place or a number (from the wording of those questions).

It runs on the CPU in plain Python (numpy is used when it is installed, for speed): no Ollama, no GPU, no download.
The weights are trained by scripts/train_neural.py and stored in weights.json next to this file.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from .text import FEATURES, TYPES

WEIGHTS = Path(__file__).with_name("weights.json")


class Net:
    def __init__(self, data: dict):
        if data.get("features") != FEATURES:
            raise ValueError("the weights were trained on other features: run scripts/train_neural.py again")
        self.mean = data["mean"]
        self.std = data["std"]
        self.layers = [(layer["W"], layer["b"]) for layer in data["layers"]]   # W: inputs × outputs
        self.info = data.get("info", {})
        try:
            import numpy as np
        except ImportError:                     # the app does not need numpy: plain Python is fast enough
            self._np = None
        else:
            self._np = np
            self._arrays = [(np.asarray(W, dtype=np.float32), np.asarray(b, dtype=np.float32)) for W, b in self.layers]
            self._mean = np.asarray(self.mean, dtype=np.float32)
            self._std = np.asarray(self.std, dtype=np.float32)

    def run(self, rows: list[list[float]]) -> list[tuple[float, list[float]]]:
        """(score, probabilities of TYPES) for every feature row."""
        if not rows:
            return []
        outputs = self._run_numpy(rows) if self._np is not None else [self._run_one(r) for r in rows]
        result = []
        for out in outputs:
            logits = list(out[1:])
            top = max(logits)
            exp = [math.exp(v - top) for v in logits]
            total = sum(exp)
            result.append((float(out[0]), [e / total for e in exp]))
        return result

    def _run_numpy(self, rows):
        np = self._np
        h = (np.asarray(rows, dtype=np.float32) - self._mean) / self._std
        for k, (W, b) in enumerate(self._arrays):
            h = h @ W + b
            if k < len(self._arrays) - 1:
                h = np.maximum(h, 0.0)
        return h.tolist()

    def _run_one(self, row: list[float]) -> list[float]:
        h = [(v - m) / s for v, m, s in zip(row, self.mean, self.std)]
        for k, (W, b) in enumerate(self.layers):
            out = list(b)
            for v, weights in zip(h, W):
                if v:
                    for o, w in enumerate(weights):
                        out[o] += v * w
            h = [max(0.0, v) for v in out] if k < len(self.layers) - 1 else out
        return h


@lru_cache(maxsize=1)
def load() -> Net | None:
    """The trained network, or None when weights.json is missing or does not fit (the app then uses templates)."""
    try:
        return Net(json.loads(WEIGHTS.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def type_name(probabilities: list[float]) -> str:
    return TYPES[max(range(len(probabilities)), key=probabilities.__getitem__)]

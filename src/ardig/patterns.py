"""Mønstrene i et flybilde, sett av en liten ferdigtrent bildemodell. Valgfritt.

Modellen er DINOv2 small fra Meta, med lisensen Apache 2.0. Den kjenner ikke til
arealtyper, men gir like tall til steder som ligner på hverandre, også når det er
teksturen og omgivelsene som er like, og ikke bare fargen. Den går på prosessoren
på maskinen, og ingen bilder sendes noe sted. Krever numpy og onnxruntime.
"""

from __future__ import annotations

import hashlib
import os
from importlib.util import find_spec
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .edges import Picture, blend

URL = (
    "https://huggingface.co/onnx-community/dinov2-small-ONNX/resolve/"
    "08c606e3123472a388efa59181b677d428f69bbd/onnx/model_quantized.onnx"
)
DIGEST = "7cfc69bd1874d20b9dbecdab057f21aeac7b90c2f560bd0fb66af86c78024f62"
"""SHA-256 til filen, så ingenting annet enn akkurat denne modellen blir brukt."""
FILE = "dinov2-small.onnx"

VIEW = 120.0
"""Hvor stort område rundt stedet modellen ser, i meter."""
PIXELS = 420
"""Bredden på bildet modellen får. Flere piksler gir ikke bedre forslag, bare lengre ventetid."""
CELL = 14
"""Modellen gir ett svar for hver rute på så mange piksler."""
TRAITS = 32
"""Så mange trekk beholdes, de som varierer mest i bildet."""
WEIGHT = 8.0
"""Hvor mye trekkene teller ved siden av fargene, som går fra 0 til 255."""
MEAN = np.array([0.485, 0.456, 0.406], np.float32) * 255
SPREAD = np.array([0.229, 0.224, 0.225], np.float32) * 255
"""Fargene modellen er trent med."""


class Traits(NamedTuple):
    """Trekkene i et rutenett rundt et sted, med nord opp."""

    values: np.ndarray
    """Rad, kolonne og trekk."""
    left: float
    top: float

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Trekkene på stedene, jevnet mellom de fire nærmeste rutene. Utenfor brukes den nærmeste."""
        cell = VIEW / len(self.values)
        return blend(self.values, (x - self.left) / cell - 0.5, (self.top - y) / cell - 0.5)


def available() -> bool:
    """Om onnxruntime er installert."""
    return find_spec("onnxruntime") is not None


def genuine(content: bytes) -> bool:
    """Om innholdet er modellen som er prøvd."""
    return hashlib.sha256(content).hexdigest() == DIGEST


class Model:
    """Modellen, lastet fra filen."""

    def __init__(self, file: Path):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        # Resten av maskinen skal ha noe igjen til kartet.
        options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
        options.log_severity_level = 3
        self._session = onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])

    def look(self, picture: Picture, place: tuple[float, float]) -> Traits:
        """Trekkene rundt stedet. Tar 0,2 sekunder på en vanlig PC, så kall den i bakgrunnen."""
        left, top = place[0] - VIEW / 2, place[1] + VIEW / 2
        at = (np.arange(PIXELS) + 0.5) * VIEW / PIXELS
        columns = (left - picture.left + at) / picture.resolution - 0.5
        rows = (picture.top - top + at) / picture.resolution - 0.5
        view = blend(picture.pixels[..., :3], columns[None], rows[:, None])
        ready = ((view - MEAN) / SPREAD).astype(np.float32).transpose(2, 0, 1)[None]
        answer = self._session.run(None, {"pixel_values": ready})[0][0, 1:]
        return Traits(reduce(answer) * WEIGHT, left, top)


def reduce(answer: np.ndarray) -> np.ndarray:
    """Svaret for hver rute, med bare retningene det varierer mest i (prinsipalkomponenter)."""
    centered = answer.astype(np.float64) - answer.mean(axis=0)
    _, directions = np.linalg.eigh(centered.T @ centered)
    side = round(len(answer) ** 0.5)
    return (centered @ directions[:, ::-1][:, :TRAITS]).reshape(side, side, -1).astype(np.float32)

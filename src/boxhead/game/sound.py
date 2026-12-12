"""Positioned sound cues shared by the solo and network simulations."""
from dataclasses import dataclass

from pygame import Vector2

CUE_LIFETIME = 0.6


@dataclass(frozen=True)
class SoundCue:
    sequence: int
    kind: str
    position: Vector2
    at: float

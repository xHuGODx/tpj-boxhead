"""Movement intent shared by local and network input."""

from dataclasses import dataclass

from pygame import Vector2


@dataclass(frozen=True)
class Move:
    direction: Vector2

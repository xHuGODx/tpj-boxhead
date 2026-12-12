"""Câmara: conversão entre coordenadas do mundo e do ecrã."""

from __future__ import annotations

import math

from pygame import Rect, Vector2


class Camera:
    def __init__(self, viewport: tuple[int, int], bounds: Rect | None = None) -> None:
        self.viewport = Vector2(viewport)
        self._bounds = bounds.copy() if bounds is not None else None
        self.center = self._framed_center(Vector2())

    def _framed_center(self, target: Vector2) -> Vector2:
        if self._bounds is None:
            return Vector2(target)
        bounds = self._bounds
        half = self.viewport / 2
        margin_x = max(0.0, bounds.width / 2 - half.x)
        margin_y = max(0.0, bounds.height / 2 - half.y)
        center_x = bounds.left + bounds.width / 2
        center_y = bounds.top + bounds.height / 2
        return Vector2(
            max(center_x - margin_x, min(center_x + margin_x, target.x)),
            max(center_y - margin_y, min(center_y + margin_y, target.y)),
        )

    def snap(self, target: Vector2) -> None:
        """Centra imediatamente, sem suavização (início de partida)."""
        self.center = self._framed_center(target)

    def follow(self, target: Vector2, dt: float, speed: float = 8.0) -> None:
        """Aproxima-se do alvo; o resultado não depende do frame rate."""
        factor = 1.0 - math.exp(-speed * dt)
        self.center += (self._framed_center(target) - self.center) * factor

    def world_to_screen(self, point: Vector2) -> Vector2:
        return point - self.center + self.viewport / 2

    def screen_to_world(self, point: Vector2) -> Vector2:
        return point + self.center - self.viewport / 2

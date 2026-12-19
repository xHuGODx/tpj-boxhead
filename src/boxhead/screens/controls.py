"""Translate configurable Pygame keys into movement and firing input."""
from collections.abc import Set
import pygame

DEFAULT_CONTROLS = {"up": pygame.K_w, "left": pygame.K_a, "down": pygame.K_s,
                    "right": pygame.K_d, "shoot": pygame.K_SPACE}
CONTROL_KEYS = tuple(DEFAULT_CONTROLS.values())


def read_controls(pressed: Set[int], bindings: dict | None = None) -> tuple[int, int, bool]:
    keys = {**DEFAULT_CONTROLS, **(bindings or {})}
    return (int(keys["right"] in pressed) - int(keys["left"] in pressed),
            int(keys["down"] in pressed) - int(keys["up"] in pressed),
            keys["shoot"] in pressed)

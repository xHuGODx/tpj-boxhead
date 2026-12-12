"""Translate Pygame keys into movement and firing input for a match."""

from collections.abc import Set

import pygame

CONTROL_KEYS = (pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_SPACE)


def read_controls(pressed: Set[int]) -> tuple[int, int, bool]:
    return (
        int(pygame.K_d in pressed) - int(pygame.K_a in pressed),
        int(pygame.K_s in pressed) - int(pygame.K_w in pressed),
        pygame.K_SPACE in pressed,
    )

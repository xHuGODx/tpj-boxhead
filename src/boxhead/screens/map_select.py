"""Map and loadout selection for solo runs."""
from collections.abc import Callable

import pygame

from boxhead.rendering.catalog import catalog
from boxhead.core.state import State
from boxhead.rendering.map_art import MapArt
from boxhead.rendering.sprites import SpritePainter
from boxhead.game.maps.definitions import MAPS

PREVIEW_SIZE = (174, 116)


class MapSelectState(State):
    def __init__(
        self, on_select: Callable[[str], None], on_back: Callable[[], None], selected: str,
        weapons: tuple[str, ...] = ("Pistol",), selected_weapon: str = "Pistol",
        on_weapon: Callable[[str], None] | None = None,
    ):
        self._on_select = on_select
        self._on_back = on_back
        self._keys = tuple(MAPS)
        self._cursor = self._keys.index(selected)
        self._weapons = weapons
        self._weapon_cursor = weapons.index(selected_weapon) if selected_weapon in weapons else 0
        self._on_weapon = on_weapon

    def enter(self):
        self._title = pygame.font.Font(None, 54)
        self._body = pygame.font.Font(None, 30)
        self._small = pygame.font.Font(None, 24)
        painter = SpritePainter(catalog())
        painter.prepare([m.thumbnail for m in MAPS.values() if m.thumbnail is not None])
        self._previews = {}
        for key, definition in MAPS.items():
            if definition.theme:
                preview = MapArt(definition.theme).preview(definition, PREVIEW_SIZE)
            else:
                preview = painter.image(definition.thumbnail, PREVIEW_SIZE)
            self._previews[key] = preview

    def handle_event(self, event):
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self._on_back()
        elif key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            step = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
            self._cursor = (self._cursor + step) % len(self._keys)
        elif key in (pygame.K_q, pygame.K_e, pygame.K_w, pygame.K_s, pygame.K_UP, pygame.K_DOWN):
            step = -1 if key in (pygame.K_q, pygame.K_w, pygame.K_UP) else 1
            self._weapon_cursor = (self._weapon_cursor + step) % len(self._weapons)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE) and not getattr(event, "repeat", False):
            if self._on_weapon is not None:
                self._on_weapon(self._weapons[self._weapon_cursor])
            self._on_select(self._keys[self._cursor])

    def update(self, dt):
        pass

    @staticmethod
    def _center_text(surface, font, value, center, color):
        text = font.render(value, True, color)
        surface.blit(text, text.get_rect(center=center))

    def draw(self, surface):
        surface.fill((19, 23, 29))
        width, height = surface.get_size()
        accent, muted = (255, 220, 120), (170, 180, 190)
        self._center_text(surface, self._title, "CHOOSE MAP", (width//2, 88), (235, 77, 76))
        card_width, gap = 192, 12
        total = len(self._keys) * (card_width + gap) - gap
        top = height//2 - 170
        for index, key in enumerate(self._keys):
            definition = MAPS[key]
            rect = pygame.Rect((width-total)//2 + index*(card_width+gap), top, card_width, 204)
            selected = index == self._cursor
            color = accent if selected else (74, 84, 99)
            pygame.draw.rect(surface, (28, 32, 42), rect, border_radius=10)
            pygame.draw.rect(surface, color, rect, 3 if selected else 1, border_radius=10)
            preview = self._previews[key]
            surface.blit(preview, preview.get_rect(midtop=(rect.centerx, rect.y+12)))
            self._center_text(surface, self._body, definition.name, (rect.centerx, rect.y+152), (235, 235, 240))
            mode = "Endless world" if definition.infinite else "Bounded arena"
            self._center_text(surface, self._small, mode, (rect.centerx, rect.y+182), accent if selected else muted)
        description = MAPS[self._keys[self._cursor]].description
        self._center_text(surface, self._small, description, (width//2, top+235), muted)
        weapon = self._weapons[self._weapon_cursor]
        self._center_text(surface, self._body, f"Run weapon  < {weapon} >  (W/S or Q/E)",
                          (width//2, height-145), accent)
        self._center_text(surface, self._small, "A/D map · SPACE / ENTER play · ESC back",
                          (width//2, height-70), muted)

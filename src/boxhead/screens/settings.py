"""Options screen: remappable gameplay keys and audio/display preferences."""
from collections.abc import Callable
import pygame
from boxhead.core.state import State

ACTIONS = (("Move up", "up"), ("Move left", "left"), ("Move down", "down"),
           ("Move right", "right"), ("Shoot", "shoot"))
DEFAULT_KEYS = {"up": pygame.K_w, "left": pygame.K_a, "down": pygame.K_s,
                "right": pygame.K_d, "shoot": pygame.K_SPACE}


def key_name(key: int) -> str:
    return pygame.key.name(key).upper()


class SettingsState(State):
    def __init__(self, preferences: dict, save: Callable[[dict], None], back: Callable[[], None],
                 toggle_fullscreen: Callable[[], None], is_fullscreen: Callable[[], bool]):
        self.preferences, self._save, self._back = preferences, save, back
        self._toggle_fullscreen, self._is_fullscreen = toggle_fullscreen, is_fullscreen
        self.keys = {**DEFAULT_KEYS, **preferences.get("controls", {})}
        self.music = float(preferences.get("music_volume", .18))
        self.sfx = float(preferences.get("sfx_volume", 1.0))
        self.cursor = 0
        self.waiting = False
        self.rows = ["up", "left", "down", "right", "shoot", "music", "sfx", "fullscreen", "back"]

    def enter(self):
        self.title = pygame.font.Font(None, 72)
        self.font = pygame.font.Font(None, 34)
        self.small = pygame.font.Font(None, 24)

    def _persist(self):
        self.preferences["controls"] = dict(self.keys)
        self.preferences["music_volume"] = round(self.music, 2)
        self.preferences["sfx_volume"] = round(self.sfx, 2)
        self._save(self.preferences)

    def handle_event(self, event):
        if event.type != pygame.KEYDOWN:
            return
        if self.waiting:
            if event.key == pygame.K_ESCAPE:
                self.waiting = False
                return
            if event.key not in self.keys.values():
                action = self.rows[self.cursor]
                self.keys[action] = event.key
                self.waiting = False
                self._persist()
            return
        if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self._back()
        elif event.key in (pygame.K_UP, pygame.K_w):
            self.cursor = (self.cursor - 1) % len(self.rows)
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            self.cursor = (self.cursor + 1) % len(self.rows)
        elif event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            delta = -0.05 if event.key in (pygame.K_LEFT, pygame.K_a) else 0.05
            row = self.rows[self.cursor]
            if row == "music": self.music = max(0, min(1, self.music + delta)); self._persist()
            elif row == "sfx": self.sfx = max(0, min(1, self.sfx + delta)); self._persist()
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            row = self.rows[self.cursor]
            if row in self.keys: self.waiting = True
            elif row == "fullscreen": self._toggle_fullscreen()
            elif row == "back": self._back()

    def update(self, dt):
        pass

    def draw(self, surface):
        surface.fill((17, 22, 30))
        w, h = surface.get_size(); cx = w // 2
        heading = self.title.render("OPTIONS", True, (239, 82, 79))
        surface.blit(heading, heading.get_rect(center=(cx, 85)))
        labels = []
        for action, key in ACTIONS:
            value = "PRESS A KEY..." if self.waiting and self.rows[self.cursor] == key else key_name(self.keys[key])
            labels.append((key, f"{action:<16} {value}"))
        labels += [("music", f"Music volume       {round(self.music*100)}%"),
                   ("sfx", f"Sound effects      {round(self.sfx*100)}%"),
                   ("fullscreen", f"Fullscreen          {'ON' if self._is_fullscreen() else 'OFF'}"),
                   ("back", "Back")]
        start_y = 170
        for i, (row, label) in enumerate(labels):
            selected = i == self.cursor
            color = (255, 214, 125) if selected else (220, 226, 234)
            text = self.font.render(("›  " if selected else "   ") + label, True, color)
            surface.blit(text, text.get_rect(center=(cx, start_y + i*43)))

"""LAN co-op entry screen."""
import pygame
from boxhead.core.state import State


class CoopMenuState(State):
    def __init__(self, on_host, on_join, on_back):
        self.actions = [("Host Game", on_host), ("Find Game", on_join), ("Back", on_back)]
        self.cursor = 0

    def enter(self):
        self.title = pygame.font.Font(None, 68)
        self.body = pygame.font.Font(None, 38)
        self.small = pygame.font.Font(None, 25)

    def handle_event(self, event):
        if event.type != pygame.KEYDOWN:
            return
        if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self.actions[2][1]()
        elif event.key in (pygame.K_UP, pygame.K_w):
            self.cursor = (self.cursor - 1) % len(self.actions)
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            self.cursor = (self.cursor + 1) % len(self.actions)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.actions[self.cursor][1]()

    def update(self, dt):
        pass

    def draw(self, surface):
        surface.fill((16, 20, 27))
        w, h = surface.get_size()
        title = self.title.render("CO-OP", True, (235, 77, 76))
        surface.blit(title, title.get_rect(center=(w // 2, h // 2 - 150)))
        subtitle = self.small.render("PLAY TOGETHER ON YOUR LOCAL NETWORK", True, (145, 158, 176))
        surface.blit(subtitle, subtitle.get_rect(center=(w // 2, h // 2 - 100)))
        panel = pygame.Rect(0, 0, min(520, int(w * .8)), 230)
        panel.center = (w // 2, h // 2 + 35)
        pygame.draw.rect(surface, (27, 34, 45), panel, border_radius=18)
        pygame.draw.rect(surface, (55, 66, 82), panel, 1, border_radius=18)
        for i, (label, _) in enumerate(self.actions):
            rect = pygame.Rect(panel.x + 18, panel.y + 18 + i * 68, panel.width - 36, 54)
            if i == self.cursor:
                pygame.draw.rect(surface, (54, 65, 80), rect, border_radius=10)
                pygame.draw.rect(surface, (255, 207, 100), rect, 2, border_radius=10)
            text = self.body.render(label, True, (255, 220, 130) if i == self.cursor else (220, 226, 235))
            surface.blit(text, text.get_rect(center=rect.center))

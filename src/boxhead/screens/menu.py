"""Ecrã inicial: jogar, abrir a loja ou sair."""

from collections.abc import Callable

import pygame

from boxhead.core.state import State


class MenuState(State):
    def __init__(
        self,
        on_start: Callable[[], None],
        on_quit: Callable[[], None],
        on_shop: Callable[[], None] | None = None,
        balance: int | None = None,
        notice: str | None = None,
        on_options: Callable[[], None] | None = None,
        on_encyclopedia: Callable[[], None] | None = None,
        on_dev_arena: Callable[[], None] | None = None,
        on_host: Callable[[], None] | None = None,
        on_join: Callable[[], None] | None = None,
        on_coop: Callable[[], None] | None = None,
    ) -> None:
        self._on_quit = on_quit
        self._balance = balance
        self._notice = notice
        self._items: list[tuple[str | Callable[[], str], Callable[[], None]]] = [("Play", on_start)]
        if on_coop is not None:
            self._items.append(("Co-op", on_coop))
        else:
            if on_host is not None:
                self._items.append(("Co-op", on_host))
            elif on_join is not None:
                self._items.append(("Co-op", on_join))
        if on_shop is not None:
            self._items.append(("Shop", on_shop))
        if on_encyclopedia is not None:
            self._items.append(("Encyclopedia", on_encyclopedia))
        if on_dev_arena is not None:
            self._items.append(("Dev Arena", on_dev_arena))
        if on_options is not None:
            self._items.append(("Options", on_options))
        self._items.append(("Quit", on_quit))
        self._cursor = 0

    @property
    def cursor(self) -> int:
        return self._cursor

    @property
    def labels(self) -> list[str]:
        return [label() if callable(label) else label for label, _ in self._items]

    def enter(self) -> None:
        self._title = pygame.font.Font(None, 100)
        self._body = pygame.font.Font(None, 38)
        self._small = pygame.font.Font(None, 24)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_ESCAPE:
            self._on_quit()
        elif event.key in (pygame.K_UP, pygame.K_LEFT, pygame.K_w, pygame.K_a):
            self._cursor = (self._cursor - 1) % len(self._items)
        elif event.key in (pygame.K_DOWN, pygame.K_RIGHT, pygame.K_s, pygame.K_d):
            self._cursor = (self._cursor + 1) % len(self._items)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self._items[self._cursor][1]()

    def update(self, dt: float) -> None:
        pass

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill((16, 20, 27))
        width, height = surface.get_size()
        center_x = width // 2

        # Subtle background panels keep the menu readable without competing with it.
        glow = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.circle(glow, (38, 48, 62, 42), (center_x, height // 2), min(width, height) // 2)
        surface.blit(glow, (0, 0))

        subtitle = self._small.render("GAME PROGRAMMING TOPICS", True, (142, 153, 169))
        surface.blit(subtitle, subtitle.get_rect(center=(center_x, max(42, height * .105))))
        title = self._title.render("BOXHEAD", True, (235, 77, 76))
        surface.blit(title, title.get_rect(center=(center_x, height * .205)))

        row_gap = min(54, max(39, int((height * .59) / max(1, len(self._items)))))
        button_h = min(46, row_gap - 5)
        panel_w = min(520, int(width * .78))
        panel_h = len(self._items) * row_gap + 28
        panel_top = int(height * .30)
        panel = pygame.Rect(0, 0, panel_w, panel_h)
        panel.centerx = center_x
        panel.top = min(panel_top, max(12, height - panel_h - 24))
        pygame.draw.rect(surface, (27, 34, 45), panel, border_radius=18)
        pygame.draw.rect(surface, (55, 66, 82), panel, 1, border_radius=18)

        for index, label in enumerate(self.labels):
            selected = index == self._cursor
            y = panel.y + 14 + index * row_gap
            rect = pygame.Rect(panel.x + 14, y, panel.width - 28, button_h)
            if selected:
                pygame.draw.rect(surface, (54, 65, 80), rect, border_radius=10)
                pygame.draw.rect(surface, (255, 207, 100), rect, 2, border_radius=10)
            color = (255, 220, 130) if selected else (220, 226, 235)
            text = self._body.render(label, True, color)
            surface.blit(text, text.get_rect(center=rect.center))

        if self._balance is not None:
            coins = self._body.render(f"COINS  {self._balance}", True, (255, 220, 120))
            surface.blit(coins, coins.get_rect(topright=(width - 30, 24)))
        if self._notice:
            warning = self._small.render(self._notice, True, (240, 150, 100))
            surface.blit(warning, warning.get_rect(center=(center_x, height - 24)))

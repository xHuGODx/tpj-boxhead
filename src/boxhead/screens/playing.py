"""Translate player input and coordinate transitions for solo matches."""

from collections.abc import Callable

import pygame

from boxhead.core.events import EventQueue
from boxhead.core.state import State, StateMachine
from boxhead.game.match import Match
from boxhead.rendering.match_view import MatchView

CONTROL_KEYS = (pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_SPACE)


def read_controls(pressed):
    return (
        int(pygame.K_d in pressed) - int(pygame.K_a in pressed),
        int(pygame.K_s in pressed) - int(pygame.K_w in pressed),
        pygame.K_SPACE in pressed,
    )


class PlayingState(State):
    def __init__(
        self,
        machine: StateMachine,
        events: EventQueue,
        on_pause: Callable[[State], None],
        on_game_over: Callable[[Match], None],
        viewport: tuple[int, int] = (1100, 700),
        world: Match | None = None,
        on_augment_choice: Callable[[State], None] | None = None,
        match_view: MatchView | None = None,
    ) -> None:
        self._on_pause = on_pause
        self._on_game_over = on_game_over
        self._on_augment_choice = on_augment_choice or (lambda state: None)

        self._world = world if world is not None else Match(events=events)
        self.match_view = match_view if match_view is not None else MatchView(self._world, viewport)
        self._pressed: set[int] = set()

    @property
    def world(self) -> Match:
        return self._world

    def enter(self) -> None:
        self.match_view.prepare()
        self._world.start_listening()
        held = pygame.key.get_pressed()
        self._pressed = {key for key in CONTROL_KEYS if held[key] and key != pygame.K_SPACE}

    def exit(self) -> None:
        self._pressed.clear()
        self._world.stop_listening()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            self._pressed.add(event.key)
            if event.key == pygame.K_ESCAPE:
                self._on_pause(self)
            elif event.key == pygame.K_F3:
                self.match_view.toggle_debug()
        elif event.type == pygame.KEYUP:
            self._pressed.discard(event.key)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self._pressed.clear()

    def update(self, dt: float) -> None:
        animations = self._world.step(dt, (read_controls(self._pressed),))
        self.match_view.update(dt, animations)
        if not self._world.live_players:
            self._on_game_over(self._world)
        elif self._world.choice_player is not None:
            self._on_augment_choice(self)

    def draw(self, surface: pygame.Surface) -> None:
        self.match_view.draw(surface)

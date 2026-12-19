"""Keyboard input and drawing for the TCP lobby and match screens."""
from time import monotonic

import pygame

from boxhead.core.state import State
from boxhead.game.augments.catalog import AUGMENTS_BY_ID
from boxhead.game.augments.offers import Offer
from boxhead.game.maps.definitions import MAPS
from boxhead.network.coop import CoopSession
from boxhead.network.transport import ConnectionLost
from boxhead.rendering.augment_cards import AugmentCards
from boxhead.rendering.build_panel import BuildPanel
from boxhead.rendering.match_view import MatchView
from boxhead.screens.controls import read_controls


class NetworkCoopState(State):
    def __init__(self, profile, on_back, on_result, viewport, *, host, seed=None, controls=None):
        self.on_back = on_back
        self.viewport = viewport
        self.view = None
        self.keys: set[int] = set()
        self.controls = controls
        self.cursor = self.build_cursor = 0
        self.lobby_cursor = 0
        self.lobbies = []
        self.offer_opened = 0.0
        self.waiting_for_choice_ack = False
        self.session = CoopSession(profile, on_result, viewport, host=host, seed=seed,
                                   on_match=self._prepare_match, on_overlay=self._overlay_changed)

    def enter(self):
        self.title = pygame.font.Font(None, 60)
        self.font = pygame.font.Font(None, 32)
        self.small = pygame.font.Font(None, 24)
        self.cards = AugmentCards()
        self.build = BuildPanel()
        pygame.key.start_text_input()

    def exit(self):
        pygame.key.stop_text_input()
        self.session.close()

    def _leave(self):
        self.session.notify_leave()
        self.on_back()

    def _prepare_match(self, world):
        self.view = MatchView(world, self.viewport, player_index=self.session.index)
        self.view.prepare()
        self.keys.clear()

    def _overlay_changed(self, offer_changed: bool):
        self.keys.clear()
        if offer_changed:
            self.cursor = 0
            self.offer_opened = monotonic()
            self.waiting_for_choice_ack = False

    def update(self, dt):
        session = self.session
        session.update(dt, read_controls(self.keys, self.controls))
        if session.phase == "setup" and not session.host:
            self.lobbies = session.discover_lobbies()[:4]
            if self.lobbies:
                self.lobby_cursor = min(self.lobby_cursor, len(self.lobbies) - 1)
        if session.phase == "match":
            view_dt = 0 if session.offer or session.paused else dt
            self.view.update(view_dt, session.take_animations())

    def _choose(self, index):
        offer = self.session.offer
        if (not offer or offer["player"] != self.session.index or self.session.paused or self.waiting_for_choice_ack
                or monotonic() - self.offer_opened < .35 or not 0 <= index < len(offer["choices"])):
            return
        choice = offer["choices"][index]
        self.session.choose(offer["id"], choice)
        if not self.session.host:
            self.waiting_for_choice_ack = True

    def handle_event(self, event):
        try:
            self._handle(event)
        except (ConnectionLost, OSError) as error:
            self.session.fail(error)
            self.keys.clear()

    def _handle(self, event):
        if self.session.phase == "setup" and event.type == pygame.TEXTINPUT:
            if self.session.host:
                allowed = "".join(c for c in event.text if c.isprintable())
                self.session.lobby_name = (self.session.lobby_name + allowed)[:32]
            return
        if event.type == pygame.KEYUP:
            self.keys.discard(event.key)
            return
        if event.type == pygame.WINDOWFOCUSLOST:
            self.keys.clear()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.session.phase == "match":
            if self.session.offer and not self.session.paused and self.session.offer["player"] == self.session.index:
                for index, rect in enumerate(self.cards.rects(self.viewport, len(self.session.offer["choices"]))):
                    if rect.collidepoint(event.pos):
                        self._choose(index)
                        break
            return
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        if key in self.keys or getattr(event, "repeat", False):
            return
        self.keys.add(key)
        if key == pygame.K_ESCAPE and self.session.phase != "match":
            self._leave()
        elif self.session.phase == "setup":
            if self.session.host:
                if key == pygame.K_BACKSPACE:
                    self.session.lobby_name = self.session.lobby_name[:-1]
                elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self.session.connect()
                    if self.session.phase != "setup":
                        pygame.key.stop_text_input()
            else:
                if key in (pygame.K_UP, pygame.K_w) and self.lobbies:
                    self.lobby_cursor = (self.lobby_cursor - 1) % len(self.lobbies)
                elif key in (pygame.K_DOWN, pygame.K_s) and self.lobbies:
                    self.lobby_cursor = (self.lobby_cursor + 1) % len(self.lobbies)
                elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.lobbies:
                    lobby = self.lobbies[self.lobby_cursor]
                    self.session.endpoint = f"{lobby['address']}:{lobby['port']}"
                    self.session.connect()
                    if self.session.phase != "setup":
                        pygame.key.stop_text_input()
        elif self.session.phase == "lobby":
            self._lobby_key(key)
        elif self.session.phase == "match":
            self._match_key(key)
        elif self.session.phase in ("result", "error"):
            if key in (pygame.K_RETURN, pygame.K_m):
                self._leave()

    def _lobby_key(self, key):
        session = self.session
        if key in (pygame.K_w, pygame.K_UP, pygame.K_s, pygame.K_DOWN):
            step = -1 if key in (pygame.K_w, pygame.K_UP) else 1
            session.select_weapon(step)
        elif session.host and key in (pygame.K_a, pygame.K_LEFT, pygame.K_d, pygame.K_RIGHT):
            step = -1 if key in (pygame.K_a, pygame.K_LEFT) else 1
            session.select_map(step)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if session.host:
                session.start_host()
            else:
                session.toggle_ready()

    def _match_key(self, key):
        if key == pygame.K_ESCAPE:
            self.session.toggle_pause()
        elif self.session.paused:
            if key == pygame.K_m:
                self._leave()
            elif key in (pygame.K_w, pygame.K_s, pygame.K_UP, pygame.K_DOWN):
                step = -1 if key in (pygame.K_w, pygame.K_UP) else 1
                self.build_cursor = max(0, self.build_cursor + step)
        elif self.session.offer and self.session.offer["player"] == self.session.index:
            if key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self._choose(key - pygame.K_1)
            elif key in (pygame.K_a, pygame.K_d, pygame.K_LEFT, pygame.K_RIGHT):
                step = -1 if key in (pygame.K_a, pygame.K_LEFT) else 1
                self.cursor = (self.cursor + step) % len(self.session.offer["choices"])
            elif key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
                self._choose(self.cursor)

    def _text(self, surface, value, y, *, font=None, color=(225, 233, 241)):
        text = (font or self.font).render(value, True, color)
        surface.blit(text, text.get_rect(center=(surface.get_width()//2, y)))

    def draw(self, surface):
        if self.session.phase == "match":
            self._draw_match(surface)
            return
        surface.fill((19, 23, 29))
        self._text(surface, "HOST CO-OP" if self.session.host else "JOIN CO-OP", 120, font=self.title)
        if self.session.phase == "setup":
            if self.session.host:
                self._text(surface, "CREATE LOBBY", 235, font=self.font)
                rect = pygame.Rect(0, 0, min(520, surface.get_width() - 80), 62)
                rect.center = (surface.get_width() // 2, 325)
                pygame.draw.rect(surface, (38, 48, 62), rect, border_radius=10)
                pygame.draw.rect(surface, (75, 91, 110), rect, 1, border_radius=10)
                self._text(surface, self.session.lobby_name + "|", 325)
                self._text(surface, "Lobby name", 278, font=self.small, color=(153, 163, 176))
                self._text(surface, "Enter  Create lobby     Esc  Back", 420, font=self.small)
                self._text(surface, "Visible to players on your local network", 470,
                           font=self.small, color=(153, 163, 176))
            else:
                self._text(surface, "AVAILABLE LOBBIES", 205, font=self.font)
                if not self.lobbies:
                    self._text(surface, "Searching for games…", 320, font=self.font)
                    self._text(surface, "Make sure both players are on the same network", 385,
                               font=self.small, color=(153, 163, 176))
                else:
                    panel = pygame.Rect(0, 0, min(650, surface.get_width() - 80),
                                        min(390, 82 * len(self.lobbies) + 24))
                    panel.center = (surface.get_width() // 2, 365)
                    pygame.draw.rect(surface, (27, 34, 45), panel, border_radius=16)
                    for i, lobby in enumerate(self.lobbies[:4]):
                        rect = pygame.Rect(panel.x + 12, panel.y + 12 + i * 82, panel.width - 24, 70)
                        selected = i == self.lobby_cursor
                        if selected:
                            pygame.draw.rect(surface, (54, 65, 80), rect, border_radius=9)
                            pygame.draw.rect(surface, (255, 207, 100), rect, 2, border_radius=9)
                        self._text(surface, lobby["name"], rect.centery - 9, font=self.font,
                                   color=(255, 220, 130) if selected else (225, 233, 241))
                        self._text(surface, "1 / 2 players", rect.centery + 17, font=self.small,
                                   color=(153, 163, 176))
                self._text(surface, "Up / Down  Select     Enter  Join     Esc  Back",
                           surface.get_height() - 48, font=self.small)
        elif self.session.phase == "lobby":
            indicator = "Ready" if self.session.ready else "Not ready"
            self._text(surface, "LOBBY", 205, color=(255, 220, 120))
            self._text(surface, f"Map   < {MAPS[self.session.map_id].name} >", 275)
            host_weapon = self.session.weapon if self.session.host else self.session.peer_weapon
            guest_weapon = self.session.peer_weapon if self.session.host else self.session.weapon
            self._text(surface, f"P1  {host_weapon}      P2  {guest_weapon or 'Waiting for player'}", 332)
            self._text(surface, indicator if guest_weapon else "Waiting for player", 388)
            hint = ("A/D map · W/S weapon · Enter start · Esc leave" if self.session.host
                    else "W/S weapon · Enter ready · Esc leave")
            self._text(surface, hint, 465, font=self.small)
        elif self.session.phase == "connecting":
            self._text(surface, "Joining lobby…", 320)
            self._text(surface, "Connecting to host", 415, font=self.small)
        elif self.session.phase == "result":
            self._text(surface, "TEAM ELIMINATED", 245)
            self._draw_result(surface)
        elif self.session.phase == "error":
            self._text(surface, "Session closed", 245)
            self._draw_result(surface)
        if self.session.status:
            self._text(surface, self.session.status[:110], 550, font=self.small, color=(255, 150, 125))

    def _draw_result(self, surface):
        if self.session.result:
            result = self.session.result
            self._text(surface, f"{result.map_name} · Round {result.round} · {result.kills} kills", 325)
            self._text(surface, f"Level {result.level} · {result.coins} coins", 375)
        self._text(surface, "Enter / Esc main menu", 465, font=self.small)

    def _draw_match(self, surface):
        if not self.session.received_snapshot:
            surface.fill((19, 23, 29))
            self._text(surface, "Loading match…", surface.get_height()//2)
            return
        self.view.draw(surface)
        if not self.session.paused and not self.session.offer:
            self._draw_teammate_marker(surface)
        if self.session.paused:
            owners = " / ".join(f"P{i+1}" for i in sorted(self.session.paused))
            action = "Esc resume" if self.session.index in self.session.paused else "Waiting for teammate"
            self.build.draw(surface, self.session.world, self.build_cursor, 0, self.session.index,
                            network_hint=f"{owners} paused · {action} · M leave match")
        elif self.session.offer:
            if self.session.offer["player"] == self.session.index:
                choices = tuple(AUGMENTS_BY_ID[key] for key in self.session.offer["choices"])
                offer = Offer(choices, choices[0].rarity, choices[0].rarity)
                shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
                shade.fill((0, 0, 0, 165))
                surface.blit(shade, (0, 0))
                self.cards.draw(surface, self.session.world, offer, self.cursor, self.waiting_for_choice_ack,
                                self.session.index)
            else:
                self._text(surface, f"P{self.session.offer['player']+1} is choosing an augment", 92,
                           color=(255, 220, 120))
        elif self.session.waiting_for_guest:
            self._text(surface, "Waiting for the other player to load", 95)
        elif self.session.waiting_for_network:
            self._text(surface, "Waiting for network data…", 95, font=self.small)

    def _draw_teammate_marker(self, surface):
        partner = self.session.world.players[1 - self.session.index]
        if not partner.alive:
            return
        point = self.view.world_to_screen(partner.position)
        viewport = surface.get_rect()
        if viewport.collidepoint(point):
            return
        bounds = viewport.inflate(-120, -220)
        origin = pygame.Vector2(bounds.center)
        direction = point - origin
        x_limit = bounds.width / 2 / abs(direction.x) if direction.x else float("inf")
        y_limit = bounds.height / 2 / abs(direction.y) if direction.y else float("inf")
        arrow = origin + direction * min(x_limit, y_limit)
        forward = direction.normalize()
        side = forward.rotate(90) * 7
        color = (110, 211, 255) if self.session.host else (255, 220, 120)
        tail = arrow - forward * 12
        pygame.draw.polygon(surface, color, (arrow + forward * 5, tail + side, tail - side))
        label = self.small.render(f"P{2 if self.session.host else 1}", True, color, (19, 23, 29))
        surface.blit(label, label.get_rect(center=arrow - forward * 27))

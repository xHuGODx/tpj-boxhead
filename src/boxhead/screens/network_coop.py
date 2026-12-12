"""TCP host/join screens and match UI. The session keeps polling through overlays."""
from time import monotonic

import pygame

from boxhead.core.state import State
from boxhead.network.replication import SnapshotMotion
from boxhead.network.session import HostMatch, NEUTRAL, checked_loadout, content_signature, make_world, upgrade_levels
from boxhead.network.transport import (
    COMMAND_LIMIT, PORT, ConnectionLost, Peer, listen, local_address, parse_address,
)
from boxhead.rendering.augment_cards import AugmentCards
from boxhead.rendering.build_panel import BuildPanel
from boxhead.shop import owned_weapons
from boxhead.screens.playing import PlayingState, read_controls
from boxhead.game.augments.rules import AUGMENTS_BY_ID, Offer
from boxhead.game.maps.definitions import MAPS
from boxhead.game.result import RunResult


class NetworkCoopState(State):
    def __init__(self, machine, profile, on_back, on_result, viewport, *, host, seed=None):
        self.machine, self.profile = machine, profile
        self.on_back, self.on_result = on_back, on_result
        self.viewport, self.host, self.seed = viewport, host, seed
        self.index = 0 if host else 1
        self.phase = "setup"
        self.endpoint = str(PORT) if host else ""
        self.status = ""
        self.peer = self.listener = None
        self.weapons = owned_weapons(profile)
        self.weapon = self.weapons[0]
        self.map_id = next(iter(MAPS))
        self.peer_weapon = None
        self.peer_profile = None
        self.ready = False
        self.match = self.world = self.view = None
        self.offer, self.paused = None, set()
        self.keys = set()
        self.cursor = self.build_cursor = 0
        self.offer_opened = 0.0
        self.waiting_for_choice_ack = False
        self.last_input = NEUTRAL
        self.input_at = self.snapshot_at = self.load_deadline = 0.0
        self.connected_at = 0.0
        self.received_snapshot = False
        self.animations = [(False, False), (False, False)]
        self.motion = SnapshotMotion()
        self.result = None
        self.reported_result = False

    def enter(self):
        self.title = pygame.font.Font(None, 60)
        self.font = pygame.font.Font(None, 32)
        self.small = pygame.font.Font(None, 24)
        self.cards = AugmentCards()
        self.build = BuildPanel()
        pygame.key.start_text_input()

    def exit(self):
        pygame.key.stop_text_input()
        if self.world is not None and not self.reported_result:
            self._report("abandoned")
        if self.world is not None and self.host:
            self.world.stop_listening()
        self._close_connection()

    def _close_connection(self):
        for connection in (self.peer, self.listener):
            if connection is not None:
                connection.close()
        self.peer = self.listener = None

    def _fail(self, error):
        if self.world is not None:
            self._report("abandoned")
            if self.host:
                self.world.stop_listening()
        self._close_connection()
        self.status = str(error) or "Connection closed"
        if self.phase != "result":
            self.phase = "error"
        self.keys.clear()

    def _connect(self):
        try:
            if self.host:
                port = int(self.endpoint)
                if not 1 <= port <= 65535:
                    raise ValueError("Port must be between 1 and 65535")
                self.listener = listen(port)
                self.endpoint = f"{local_address()}:{port}"
                self.phase = "lobby"
            else:
                self.peer = Peer.connect(parse_address(self.endpoint))
                self.connected_at = monotonic()
                self.phase = "connecting"
                self.peer.send("hello", [content_signature(), self.weapon, upgrade_levels(self.profile)])
        except (ValueError, OSError) as error:
            self.status = str(error)
            return
        self.status = ""
        pygame.key.stop_text_input()

    def _report(self, reason):
        if self.reported_result or self.world is None:
            return
        self.reported_result = True
        world = self.world
        runner = world.runners[self.index]
        self.result = RunResult(world.run_id, reason, world.stats.round, world.stats.kills,
                                runner.progression.level, runner.progression.total_xp,
                                world.stats.coins, world.elapsed, world.map.name)
        self.on_result(self.result)

    def _leave(self):
        if self.peer is not None:
            try:
                self.peer.send("leave")
                self.peer.flush()
            except (OSError, ConnectionLost):
                pass
        self.on_back()

    def _send(self, kind, data=None, **options):
        if self.peer is not None:
            self.peer.send(kind, data, **options)

    def _lobby(self):
        self._send("lobby", [self.map_id, self.weapon, self.peer_weapon, self.ready])

    def _start_host(self):
        if self.peer_profile is None or not self.ready:
            return
        weapons = (self.weapon, self.peer_weapon)
        profiles = (self.profile, self.peer_profile)
        self._create_match(self.map_id, weapons, profiles)
        self._send("start", {"map": self.map_id, "weapons": weapons, "id": self.world.run_id,
                             "upgrades": [upgrade_levels(p) for p in profiles]})
        self.load_deadline = monotonic() + 10
        self._send("snapshot", self.match.capture(), replaceable=True)

    def _create_match(self, map_id, weapons, profiles):
        if self.world and self.host:
            self.world.stop_listening()
        self.world = make_world(map_id, weapons, profiles, self.viewport, self.seed)
        self.match = HostMatch(self.world) if self.host else None
        self.view = PlayingState(self.machine, self.world.events, lambda _: None, lambda _: None,
                                 viewport=self.viewport, world=self.world)
        self.view.player_index = self.index
        self.view.prepare_view()
        self.view._camera.snap(self.world.players[self.index].position)
        self.offer, self.paused = None, set()
        self.received_snapshot = self.host
        self.keys.clear()
        self.reported_result = False
        self.result = None
        self.phase = "match"

    def _accept(self):
        if self.listener is None or self.peer is not None:
            return
        try:
            connection, _ = self.listener.accept()
        except BlockingIOError:
            return
        self.peer = Peer(connection, COMMAND_LIMIT)
        self.connected_at = monotonic()

    def _host_message(self, kind, data):
        if self.phase == "lobby":
            if kind == "hello" and self.peer_profile is None:
                signature, weapon, upgrades = data
                if signature != content_signature():
                    self._send("reject", "Both players need the same game build")
                    self.peer.flush()
                    raise ConnectionLost("The other player has a different game build")
                self.peer_profile = checked_loadout(weapon, upgrades)
                self.peer_weapon = weapon
                if self.listener is not None:
                    self.listener.close()
                    self.listener = None
                self._lobby()
            elif kind == "loadout" and self.peer_profile is not None:
                if data not in owned_weapons(self.peer_profile):
                    raise ConnectionLost("Weapon is unavailable")
                self.peer_weapon, self.ready = data, False
                self._lobby()
            elif kind == "ready" and self.peer_profile is not None and type(data) is bool:
                self.ready = data
                self._lobby()
            else:
                raise ConnectionLost("Invalid lobby command")
            return
        # Ignore commands from a completed match or a previous run.
        if self.phase != "match" or not isinstance(data, dict) or data.get("run") != self.world.run_id:
            return
        if kind == "loaded":
            self.match.loaded = True
        elif kind == "input":
            self.match.receive_input(data["value"])
        elif kind == "choose":
            offer_id, augment_id = data["value"]
            self.match.choose(1, offer_id, augment_id)
        elif kind == "pause":
            self._toggle_pause(1)

    def _client_message(self, kind, data):
        if kind == "reject":
            raise ConnectionLost(str(data))
        if kind == "lobby" and self.phase in ("connecting", "lobby", "result"):
            self.map_id, self.peer_weapon, self.weapon, self.ready = data
            self.phase = "lobby"
        elif kind == "start" and self.phase == "lobby":
            weapons = data["weapons"]
            profiles = tuple(checked_loadout(w, u) for w, u in zip(weapons, data["upgrades"], strict=True))
            self._create_match(data["map"], weapons, profiles)
            self.world.run_id = data["id"]
            self._send("loaded", {"run": self.world.run_id})
        elif kind == "snapshot" and self.phase in ("match", "result"):
            if self.phase == "result":
                return
            self.animations = self.motion.apply(self.world, data)
            self.received_snapshot = True
            self.view.replicated_burning = set(data["burning"])
            self._update_overlay(data["offer"], set(data["paused"]))
        elif kind == "result" and self.phase == "match":
            if data["id"] != self.world.run_id:
                raise ConnectionLost("Invalid match result")
            if any(type(data[key]) is not int or data[key] < 0 for key in ("coins", "round", "kills", "level")):
                raise ConnectionLost("Invalid match result")
            self.world.stats.coins = data["coins"]
            self.world.stats.round = data["round"]
            self.world.stats.kills = data["kills"]
            self.world.elapsed = data["elapsed"]
            self.world.runners[1].progression.level = data["level"]
            self.world.runners[1].progression.total_xp = data["xp"]
            self._report("death")
            self.phase = "result"
        else:
            raise ConnectionLost("Unexpected message from the host")

    def _update_overlay(self, offer, paused):
        old = self.offer["id"] if self.offer else None
        new = offer["id"] if offer else None
        if old != new or self.paused != paused:
            self.keys.clear()
            self.last_input = NEUTRAL
            self.input_at = 0
        if old != new:
            self.cursor = 0
            self.offer_opened = monotonic()
            self.waiting_for_choice_ack = False
        self.offer, self.paused = offer, paused

    def _toggle_pause(self, index):
        if index in self.match.paused:
            self.match.paused.remove(index)
        else:
            self.match.paused.add(index)
        self.match.remote_input = NEUTRAL

    def _network_update(self):
        if self.host and self.phase == "lobby":
            self._accept()
        if self.peer is None:
            return
        for kind, data in self.peer.poll():
            if kind == "leave":
                raise ConnectionLost("The other player left the session")
            if kind == "ping":
                self._send("pong")
            elif kind != "pong":
                if self.host:
                    self._host_message(kind, data)
                else:
                    self._client_message(kind, data)
        now = monotonic()
        waiting = self.phase == "connecting" or (self.host and self.phase == "lobby" and self.peer_profile is None)
        if waiting and now - self.connected_at > 5:
            raise ConnectionLost("Handshake timed out")
        if now - self.peer.last_received > 10:
            raise ConnectionLost("Connection timed out")
        if now - self.peer.last_sent > 1:
            self._send("ping")

    def update(self, dt):
        try:
            self._network_update()
            if self.phase != "match":
                return
            now = monotonic()
            controls = read_controls(self.keys) if not self.offer and not self.paused else NEUTRAL
            if self.host:
                if not self.match.loaded and now > self.load_deadline:
                    raise ConnectionLost("The other player did not finish loading")
                self.match.advance(dt, controls, self.view)
                self._update_overlay(self.match.offer, set(self.match.paused))
                self.view.animate_view(0 if self.offer or self.paused else dt, self.match.animations)
                if self.world.result:
                    self._finish_host()
                elif now >= self.snapshot_at:
                    self._send("snapshot", self.match.capture(), replaceable=True)
                    self.snapshot_at = now + .05
            else:
                if now >= self.input_at or self.last_input != controls:
                    self._send("input", {"run": self.world.run_id, "value": list(controls)})
                    self.last_input, self.input_at = controls, now + 1/30
                self.motion.advance(dt)
                self.view.animate_view(0 if self.offer or self.paused else dt, self.animations)
                self.animations = [(moving, False) for moving, _ in self.animations]
        except (ConnectionLost, OSError, TypeError, ValueError, KeyError, IndexError, OverflowError) as error:
            self._fail(error)

    def _finish_host(self):
        world = self.world
        guest = world.runners[1].progression
        self._send("result", {"id": world.run_id, "coins": world.stats.coins, "round": world.stats.round,
                              "kills": world.stats.kills, "elapsed": world.elapsed,
                              "level": guest.level, "xp": guest.total_xp})
        self._report("death")
        self.phase = "result"

    def _choose(self, index):
        offer = self.offer
        if (not offer or offer["player"] != self.index or self.paused or self.waiting_for_choice_ack
                or monotonic() - self.offer_opened < .35 or not 0 <= index < len(offer["choices"])):
            return
        choice = offer["choices"][index]
        if self.host:
            self.match.choose(0, offer["id"], choice)
            self._update_overlay(self.match.offer, set(self.match.paused))
        else:
            self._send("choose", {"run": self.world.run_id, "value": [offer["id"], choice]})
            self.waiting_for_choice_ack = True

    def handle_event(self, event):
        try:
            self._handle(event)
        except (ConnectionLost, OSError) as error:
            self._fail(error)

    def _handle(self, event):
        if self.phase == "setup" and event.type == pygame.TEXTINPUT:
            self.endpoint = (self.endpoint + "".join(c for c in event.text if c in "0123456789.:"))[:21]
            return
        if event.type == pygame.KEYUP:
            self.keys.discard(event.key)
            return
        if event.type == pygame.WINDOWFOCUSLOST:
            self.keys.clear()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.phase == "match":
            if self.offer and not self.paused and self.offer["player"] == self.index:
                for index, rect in enumerate(self.cards.rects(self.viewport, len(self.offer["choices"]))):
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
        if key == pygame.K_ESCAPE and self.phase != "match":
            self._leave()
        elif self.phase == "setup":
            if key == pygame.K_BACKSPACE:
                self.endpoint = self.endpoint[:-1]
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._connect()
        elif self.phase == "lobby":
            self._lobby_key(key)
        elif self.phase == "match":
            self._match_key(key)
        elif self.phase in ("result", "error"):
            if key in (pygame.K_RETURN, pygame.K_m):
                self._leave()

    def _lobby_key(self, key):
        if key in (pygame.K_w, pygame.K_UP, pygame.K_s, pygame.K_DOWN):
            delta = -1 if key in (pygame.K_w, pygame.K_UP) else 1
            self.weapon = self.weapons[(self.weapons.index(self.weapon) + delta) % len(self.weapons)]
            self.ready = False
            if self.host:
                self._lobby()
            else:
                self._send("loadout", self.weapon)
        elif self.host and key in (pygame.K_a, pygame.K_LEFT, pygame.K_d, pygame.K_RIGHT):
            maps = tuple(MAPS)
            delta = -1 if key in (pygame.K_a, pygame.K_LEFT) else 1
            self.map_id = maps[(maps.index(self.map_id) + delta) % len(maps)]
            self.ready = False
            self._lobby()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.host:
                self._start_host()
            else:
                self._send("ready", not self.ready)

    def _match_key(self, key):
        if key == pygame.K_ESCAPE:
            if self.host:
                self._toggle_pause(0)
                self._update_overlay(self.match.offer, set(self.match.paused))
            else:
                self._send("pause", {"run": self.world.run_id})
        elif self.paused:
            if key == pygame.K_m:
                self._leave()
            elif key in (pygame.K_w, pygame.K_s, pygame.K_UP, pygame.K_DOWN):
                step = -1 if key in (pygame.K_w, pygame.K_UP) else 1
                self.build_cursor = max(0, self.build_cursor + step)
        elif self.offer and self.offer["player"] == self.index:
            if key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self._choose(key - pygame.K_1)
            elif key in (pygame.K_a, pygame.K_d, pygame.K_LEFT, pygame.K_RIGHT):
                step = -1 if key in (pygame.K_a, pygame.K_LEFT) else 1
                self.cursor = (self.cursor + step) % len(self.offer["choices"])
            elif key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
                self._choose(self.cursor)

    def _text(self, surface, value, y, *, font=None, color=(225, 233, 241)):
        text = (font or self.font).render(value, True, color)
        surface.blit(text, text.get_rect(center=(surface.get_width()//2, y)))

    def draw(self, surface):
        if self.phase == "match":
            self._draw_match(surface)
            return
        surface.fill((19, 23, 29))
        self._text(surface, "HOST CO-OP" if self.host else "JOIN CO-OP", 120, font=self.title)
        if self.phase == "setup":
            self._text(surface, "Listen port" if self.host else "Host IPv4 address or IPv4:port", 250)
            rect = pygame.Rect(0, 0, 420, 58)
            rect.center = (surface.get_width()//2, 320)
            pygame.draw.rect(surface, (38, 48, 62), rect, border_radius=8)
            self._text(surface, self.endpoint + "|", 320)
            self._text(surface, "Enter confirm · Esc back", 410, font=self.small)
        elif self.phase == "lobby":
            indicator = "Ready" if self.ready else "Not ready"
            address = self.endpoint if self.host else f"Connected to {self.endpoint}"
            self._text(surface, address, 205, color=(255, 220, 120))
            self._text(surface, f"Map   < {MAPS[self.map_id].name} >", 275)
            host_weapon = self.weapon if self.host else self.peer_weapon
            guest_weapon = self.peer_weapon if self.host else self.weapon
            self._text(surface, f"P1  {host_weapon}      P2  {guest_weapon or 'Waiting for player'}", 332)
            self._text(surface, indicator if guest_weapon else "Waiting for player", 388)
            hint = ("A/D map · W/S weapon · Enter start · Esc leave" if self.host
                    else "W/S weapon · Enter ready · Esc leave")
            self._text(surface, hint, 465, font=self.small)
        elif self.phase == "connecting":
            self._text(surface, f"Connecting to {self.endpoint}…", 320)
            self._text(surface, "Esc cancel", 415, font=self.small)
        elif self.phase == "result":
            self._text(surface, "TEAM ELIMINATED", 245)
            self._draw_result(surface)
        elif self.phase == "error":
            self._text(surface, "Session closed", 245)
            self._draw_result(surface)
        if self.status:
            self._text(surface, self.status[:110], 550, font=self.small, color=(255, 150, 125))

    def _draw_result(self, surface):
        if self.result:
            result = self.result
            self._text(surface, f"{result.map_name} · Round {result.round} · {result.kills} kills", 325)
            self._text(surface, f"Level {result.level} · {result.coins} coins", 375)
        self._text(surface, "Enter / Esc main menu", 465, font=self.small)

    def _draw_match(self, surface):
        if not self.received_snapshot:
            surface.fill((19, 23, 29))
            self._text(surface, "Loading match…", surface.get_height()//2)
            return
        self.view.draw(surface)
        if not self.paused and not self.offer:
            self._draw_teammate_marker(surface)
        if self.paused:
            owners = " / ".join(f"P{i+1}" for i in sorted(self.paused))
            action = "Esc resume" if self.index in self.paused else "Waiting for teammate"
            self.build.draw(surface, self.world, self.build_cursor, 0, self.index,
                            network_hint=f"{owners} paused · {action} · M leave match")
        elif self.offer:
            if self.offer["player"] == self.index:
                choices = tuple(AUGMENTS_BY_ID[key] for key in self.offer["choices"])
                offer = Offer(choices, choices[0].rarity, choices[0].rarity)
                shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
                shade.fill((0, 0, 0, 165))
                surface.blit(shade, (0, 0))
                self.cards.draw(surface, self.world, offer, self.cursor, self.waiting_for_choice_ack,
                                self.index)
            else:
                self._text(surface, f"P{self.offer['player']+1} is choosing an augment", 92,
                           color=(255, 220, 120))
        elif self.host and not self.match.loaded:
            self._text(surface, "Waiting for the other player to load", 95)
        elif self.peer is not None and monotonic() - self.peer.last_received > 3:
            self._text(surface, "Waiting for network data…", 95, font=self.small)

    def _draw_teammate_marker(self, surface):
        partner = self.world.players[1 - self.index]
        if not partner.alive:
            return
        point = self.view._camera.world_to_screen(partner.position)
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
        color = (110, 211, 255) if self.host else (255, 220, 120)
        tail = arrow - forward * 12
        pygame.draw.polygon(surface, color, (arrow + forward * 5, tail + side, tail - side))
        label = self.small.render(f"P{2 if self.host else 1}", True, color, (19, 23, 29))
        surface.blit(label, label.get_rect(center=arrow - forward * 27))

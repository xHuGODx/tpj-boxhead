"""Direct TCP lobby, session lifecycle and authoritative match traffic."""
from time import monotonic

from boxhead.game.maps.definitions import MAPS
from boxhead.game.result import RunResult
from boxhead.network.replica import ReplicaMatch
from boxhead.network.replication import SnapshotMotion
from boxhead.network.session import (
    HostMatch, NEUTRAL, checked_loadout, content_signature, make_world, upgrade_levels,
)
from boxhead.network.transport import (
    COMMAND_LIMIT, PORT, ConnectionLost, LanDiscovery, Peer, listen, local_address, parse_address,
)
from boxhead.shop import owned_weapons


class CoopSession:
    def __init__(self, profile, on_result, viewport, *, host, seed=None,
                 on_match, on_overlay):
        self.profile = profile
        self.on_result = on_result
        self.on_match = on_match
        self.on_overlay = on_overlay
        self.viewport, self.host, self.seed = viewport, host, seed
        self.index = 0 if host else 1
        self.phase = "setup"
        self.endpoint = str(PORT) if host else ""
        self.lobby_name = "Player's Lobby"
        self.status = ""
        self.peer = self.listener = None
        try:
            self.discovery = LanDiscovery()
        except OSError:
            self.discovery = None
            self.status = "LAN discovery unavailable; check local network permissions"
        self.weapons = owned_weapons(profile)
        self.weapon = self.weapons[0]
        self.map_id = next(iter(MAPS))
        self.peer_weapon = None
        self.peer_profile = None
        self.ready = False
        self.match = self.world = None
        self.offer, self.paused = None, set()
        self.last_input = self._controls = NEUTRAL
        self.input_at = self.snapshot_at = self.load_deadline = 0.0
        self.connected_at = 0.0
        self.received_snapshot = False
        self.animations = [(False, False), (False, False)]
        self.motion = SnapshotMotion()
        self.result = None
        self.reported_result = False

    def close(self):
        if self.world is not None and not self.reported_result:
            self._report("abandoned")
        if self.world is not None and self.host:
            self.world.stop_listening()
        self._close_connection()
        if self.discovery is not None:
            self.discovery.close()
            self.discovery = None

    def _close_connection(self):
        for connection in (self.peer, self.listener):
            if connection is not None:
                connection.close()
        self.peer = self.listener = None

    def fail(self, error):
        if self.world is not None:
            self._report("abandoned")
            if self.host:
                self.world.stop_listening()
        self._close_connection()
        self.status = str(error) or "Connection closed"
        if self.phase != "result":
            self.phase = "error"

    def discover_lobbies(self):
        if self.discovery is None:
            return []
        return self.discovery.poll()

    def connect(self):
        try:
            if self.host:
                self.listener = listen(PORT)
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

    def notify_leave(self):
        if self.peer is not None:
            try:
                self.peer.send("leave")
                self.peer.flush()
            except (OSError, ConnectionLost):
                pass

    def _send(self, kind, data=None, **options):
        if self.peer is not None:
            self.peer.send(kind, data, **options)

    def _lobby(self):
        self._send("lobby", [self.map_id, self.weapon, self.peer_weapon, self.ready])

    def start_host(self):
        if self.peer_profile is None or not self.ready:
            return
        weapons = (self.weapon, self.peer_weapon)
        profiles = (self.profile, self.peer_profile)
        self._create_match(self.map_id, weapons, profiles)
        self._send("start", {"map": self.map_id, "weapons": weapons, "id": self.world.run_id,
                             "upgrades": [upgrade_levels(p) for p in profiles]})
        self.load_deadline = monotonic() + 10
        self._send("snapshot", self.match.capture(), replaceable=True)

    def _create_match(self, map_id, weapons, profiles, *, run_id=None):
        if self.world and self.host:
            self.world.stop_listening()
        if self.host:
            self.world = make_world(map_id, weapons, profiles, self.viewport, self.seed)
            self.match = HostMatch(self.world)
        else:
            self.world = ReplicaMatch(MAPS[map_id], weapons, run_id)
        self.offer, self.paused = None, set()
        self.received_snapshot = self.host
        self.reported_result = False
        self.result = None
        self.phase = "match"
        self._controls = NEUTRAL
        self.on_match(self.world)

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
            self._create_match(data["map"], weapons, profiles, run_id=data["id"])
            self._send("loaded", {"run": self.world.run_id})
        elif kind == "snapshot" and self.phase in ("match", "result"):
            if self.phase == "result":
                return
            self.animations = self.motion.apply(self.world, data)
            self.received_snapshot = True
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
        changed = old != new or self.paused != paused
        self.offer, self.paused = offer, paused
        if changed:
            self.last_input = self._controls = NEUTRAL
            self.input_at = 0
            self.on_overlay(old != new)

    def _toggle_pause(self, index):
        if index in self.match.paused:
            self.match.paused.remove(index)
        else:
            self.match.paused.add(index)
        self.match.remote_input = NEUTRAL

    def toggle_pause(self):
        if self.host:
            self._toggle_pause(0)
            self._update_overlay(self.match.offer, set(self.match.paused))
        else:
            self._send("pause", {"run": self.world.run_id})

    def choose(self, offer_id, augment_id):
        if self.host:
            self.match.choose(0, offer_id, augment_id)
            self._update_overlay(self.match.offer, set(self.match.paused))
        else:
            self._send("choose", {"run": self.world.run_id, "value": [offer_id, augment_id]})

    def select_weapon(self, step: int):
        index = (self.weapons.index(self.weapon) + step) % len(self.weapons)
        self.weapon, self.ready = self.weapons[index], False
        if self.host:
            self._lobby()
        else:
            self._send("loadout", self.weapon)

    def select_map(self, step: int):
        maps = tuple(MAPS)
        self.map_id = maps[(maps.index(self.map_id) + step) % len(maps)]
        self.ready = False
        self._lobby()

    def toggle_ready(self):
        self._send("ready", not self.ready)

    @property
    def waiting_for_network(self) -> bool:
        return self.peer is not None and monotonic() - self.peer.last_received > 3

    @property
    def waiting_for_guest(self) -> bool:
        return self.host and self.match is not None and not self.match.loaded

    def take_animations(self):
        if self.host:
            return self.match.animations
        animations = self.animations
        self.animations = [(moving, False) for moving, _ in animations]
        return animations

    def _network_update(self):
        if self.discovery is not None:
            if self.host and self.phase == "lobby" and self.listener is not None:
                self.discovery.announce(self.lobby_name, PORT)
            elif not self.host and self.phase == "setup":
                self.discovery.poll()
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

    def update(self, dt, controls):
        self._controls = controls
        try:
            self._network_update()
            if self.phase != "match":
                return
            now = monotonic()
            controls = self._controls if not self.offer and not self.paused else NEUTRAL
            if self.host:
                if not self.match.loaded and now > self.load_deadline:
                    raise ConnectionLost("The other player did not finish loading")
                self.match.advance(dt, controls)
                self._update_overlay(self.match.offer, set(self.match.paused))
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
        except (ConnectionLost, OSError, TypeError, ValueError, KeyError, IndexError, OverflowError) as error:
            self.fail(error)

    def _finish_host(self):
        world = self.world
        guest = world.runners[1].progression
        self._send("result", {"id": world.run_id, "coins": world.stats.coins, "round": world.stats.round,
                              "kills": world.stats.kills, "elapsed": world.elapsed,
                              "level": guest.level, "xp": guest.total_xp})
        self._report("death")
        self.phase = "result"

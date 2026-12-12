"""Network session, with the host as the sole authority on gameplay and rewards."""
from functools import lru_cache
from hashlib import sha256
from random import Random
from time import monotonic

from pygame import Vector2

from boxhead.rendering.assets import ASSETS_ROOT
from boxhead.profile import Profile
from boxhead.shop import UPGRADES, UPGRADES_BY_ID, owned_weapons, profile_modifiers
from boxhead.game.augments.rules import AUGMENTS
from boxhead.game.maps.definitions import MAPS
from boxhead.game.rounds import DEFAULT_ROUNDS
from boxhead.game.player import Player
from boxhead.game.weapons.definitions import WEAPONS
from boxhead.game.match import Match
from boxhead.network.replication import snapshot
from boxhead.network.transport import ConnectionLost

STEP = 1 / 60
NEUTRAL = (0, 0, False)


@lru_cache(maxsize=1)
def content_signature():
    # The same packaged and source builds use the same catalogs and asset manifest.
    digest = sha256(repr((WEAPONS, UPGRADES, AUGMENTS, DEFAULT_ROUNDS, MAPS)).encode("utf-8"))
    digest.update((ASSETS_ROOT / "manifest.json").read_bytes())
    return digest.hexdigest()


def upgrade_levels(profile):
    return {key: min(profile.level(key), definition.max_level)
            for key, definition in UPGRADES_BY_ID.items() if profile.level(key) > 0}


def checked_loadout(weapon, upgrades):
    if not isinstance(weapon, str) or not isinstance(upgrades, dict):
        raise ConnectionLost("Invalid player loadout")
    for key, count in upgrades.items():
        definition = UPGRADES_BY_ID.get(key)
        if definition is None or type(count) is not int or not 0 <= count <= definition.max_level:
            raise ConnectionLost("Invalid upgrade level")
    profile = Profile(upgrades=upgrades)
    if weapon not in owned_weapons(profile):
        raise ConnectionLost("Weapon is unavailable")
    return profile


def make_world(map_id, weapons, profiles, viewport, seed=None):
    definition = MAPS[map_id]
    starts = (definition.player_start, definition.player_start + Vector2(definition.partner_start_offset))
    players = [Player(position=Vector2(point), owned_weapons=owned_weapons(profile),
                      weapon_slot=next(i for i, item in enumerate(WEAPONS) if item.name == weapon))
               for point, profile, weapon in zip(starts, profiles, weapons, strict=True)]
    return Match(map=definition, player=players[0], partner=players[1],
                 base_modifiers=profile_modifiers(profiles[0]),
                 partner_modifiers=profile_modifiers(profiles[1]),
                 viewport=viewport, rng=Random(seed))


class HostMatch:
    def __init__(self, world):
        self.world = world
        world.start_listening()
        self.loaded = False
        self.paused: set[int] = set()
        self.remote_input = NEUTRAL
        self.remote_input_at = 0.0
        self.animations = [(False, False), (False, False)]
        self._time_bank = 0.0
        self.offer = None
        self.offer_id = 0

    def receive_input(self, values):
        if not isinstance(values, list) or len(values) != 3:
            raise ConnectionLost("Invalid movement command")
        x, y, fire = values
        if type(x) is not int or type(y) is not int or x not in (-1, 0, 1) or y not in (-1, 0, 1):
            raise ConnectionLost("Invalid movement command")
        if type(fire) is not bool:
            raise ConnectionLost("Invalid fire command")
        self.remote_input = (x, y, fire)
        self.remote_input_at = monotonic()

    def choose(self, player_index, offer_id, augment_id):
        offer = self.offer
        if (self.paused or offer is None or offer["id"] != offer_id
                or offer["player"] != player_index or augment_id not in offer["choices"]):
            return
        chosen = next(a for a in self.world.runners[player_index].offer.choices if a.id == augment_id)
        self.world.choose_augment(chosen, player_index)
        self.offer = None
        self.remote_input = NEUTRAL
        self._open_choice()

    def _open_choice(self):
        while self.offer is None and (index := self.world.choice_player) is not None:
            offer = self.world.draw_offer(player_index=index)
            if offer.choices:
                self.offer_id += 1
                self.offer = {"id": self.offer_id, "player": index, "choices": [a.id for a in offer.choices]}
                break
            self.world.runners[index].progression.consume_choice()
            self.world.clear_offer(index)

    def advance(self, dt, local_input, view):
        if not self.loaded or self.paused or self.offer or self.world.result:
            self._time_bank = 0
            return
        remote = self.remote_input if monotonic() - self.remote_input_at < .25 else NEUTRAL
        self._time_bank += min(dt, .1)
        moved, fired = [False, False], [False, False]
        while self._time_bank >= STEP:
            self._time_bank -= STEP
            for index, (is_moving, did_fire) in enumerate(view.advance_world(STEP, (local_input, remote))):
                moved[index] = is_moving
                fired[index] |= did_fire
            if not self.world.live_players:
                self.world.finish("death")
                break
            self._open_choice()
            if self.offer:
                self.remote_input = NEUTRAL
                break
        self.animations = list(zip(moved, fired))

    def capture(self):
        return snapshot(self.world, self.animations, self.offer, self.paused)

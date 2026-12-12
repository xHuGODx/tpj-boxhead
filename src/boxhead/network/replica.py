"""Client read model for rendering. It has no combat or match update methods."""
from dataclasses import dataclass, field

from pygame import Rect, Vector2

from boxhead.game.augments.attributes import Modifiers, derive_weapon
from boxhead.game.augments.catalog import Augment
from boxhead.game.enemies.definitions import EnemyDef
from boxhead.game.effects import Body, Fx
from boxhead.game.loot import AmmoPickup
from boxhead.game.maps.barrels import Barrels
from boxhead.game.maps.definitions import MapDefinition, ObstacleDef
from boxhead.game.player import PlayerMetrics
from boxhead.game.progression import AugmentChoice, DEFAULT_CURVE
from boxhead.game.rounds import DEFAULT_ROUNDS, Phase
from boxhead.game.sound import SoundCue
from boxhead.game.weapons.definitions import WEAPONS


@dataclass
class ReplicaPlayer(PlayerMetrics):
    position: Vector2
    selected_slot: int
    ammo: int
    orientation: Vector2 = field(default_factory=lambda: Vector2(0, 1))
    health: float = 100.0
    modifiers: Modifiers = field(default_factory=Modifiers)
    temporary_move: float = 0.0
    temporary_as: float = 0.0
    revivals_used: int = 0

    @property
    def weapon(self):
        base = WEAPONS[self.selected_slot]
        return derive_weapon(base, self.modifiers.for_weapon(base.name),
                             self.attack_damage, self.attack_speed)


@dataclass
class ReplicaProgress:
    level: int = 1
    xp: float = 0.0
    total_xp: float = 0.0
    choices: tuple[AugmentChoice, ...] = ()

    @property
    def pending_choices(self) -> int:
        return len(self.choices)

    @property
    def next_choice(self) -> AugmentChoice | None:
        return self.choices[0] if self.choices else None

    @property
    def xp_ratio(self) -> float:
        return self.xp / DEFAULT_CURVE.xp_for_next(self.level)


@dataclass
class ReplicaInventory:
    stacks_by_id: dict[str, tuple[Augment, int]] = field(default_factory=dict)

    def owned(self):
        return self.stacks_by_id.values()

    def stacks(self, augment_id: str) -> int:
        entry = self.stacks_by_id.get(augment_id)
        return entry[1] if entry else 0


@dataclass(frozen=True)
class ReplicaCombat:
    # The wire format currently only carries the effective temporary modifiers.
    slip_hits: int = 0
    rhythm_hits: int = 0


@dataclass
class ReplicaRunner:
    player: ReplicaPlayer
    progression: ReplicaProgress = field(default_factory=ReplicaProgress)
    inventory: ReplicaInventory = field(default_factory=ReplicaInventory)
    combat: ReplicaCombat = field(default_factory=ReplicaCombat)


@dataclass
class ReplicaEnemy:
    id: int
    definition: EnemyDef
    position: Vector2
    orientation: Vector2
    health: float
    max_health: float
    alive: bool
    visual: str
    windup_progress: float
    is_elite: bool
    is_prismatic: bool
    is_empowered: bool

    @property
    def radius(self) -> float:
        return self.definition.radius

    @property
    def is_boss(self) -> bool:
        return self.definition.is_boss


@dataclass(frozen=True)
class ReplicaShot:
    position: Vector2
    velocity: Vector2
    radius: float
    sprite_key: str
    critical: bool


@dataclass
class ReplicaLoot:
    pickups: list[AmmoPickup] = field(default_factory=list)


@dataclass
class ReplicaRound:
    round_number: int = 0
    phase: Phase = Phase.INTERMISSION
    intermission_left: float = DEFAULT_ROUNDS.first_intermission
    pending: int = 0
    is_boss_round: bool = False
    config = DEFAULT_ROUNDS


@dataclass
class ReplicaScore:
    round: int = 0
    kills: int = 0
    coins: int = 0


class ReplicaTerrain:
    def __init__(self, definition: MapDefinition):
        self.bounds = Rect(definition.bounds)
        self.name = definition.name
        self.infinite = definition.infinite
        self.theme = definition.theme
        self.tile_size = definition.tile_size
        self.floor_tiles = definition.floor_tiles
        self.wall_thickness = definition.wall_thickness
        self.obstacles = definition.obstacles
        self.decorations = definition.decorations


class ReplicaMatch:
    """The guest's view of an authoritative run, assembled from snapshots."""

    coop = True

    def __init__(self, map_definition: MapDefinition, weapons, run_id: str):
        self.run_id = run_id
        self.map = ReplicaTerrain(map_definition)
        starts = (map_definition.player_start,
                  map_definition.player_start + Vector2(map_definition.partner_start_offset))
        self.players = tuple(
            ReplicaPlayer(Vector2(position), slot, WEAPONS[slot].starting_ammo)
            for position, name in zip(starts, weapons, strict=True)
            for slot in (next(i for i, weapon in enumerate(WEAPONS) if weapon.name == name),)
        )
        self.runners = tuple(ReplicaRunner(player) for player in self.players)
        self.director = ReplicaRound()
        self.stats = ReplicaScore()
        self.enemies: list[ReplicaEnemy] = []
        self.corpses: list[ReplicaEnemy] = []
        self.projectiles: list[ReplicaShot] = []
        self.ammo_drops = ReplicaLoot()
        self.bodies: list[Body] = []
        self.fx: list[Fx] = []
        self.sound_cues: list[SoundCue] = []
        self.burning_enemy_ids: set[int] = set()
        self.barrel_damage: dict[tuple[int, int, int], float] = {}
        self.elapsed = 0.0
        self.ammo_notice_left = 0.0

    @property
    def player(self) -> ReplicaPlayer:
        return self.players[0]

    @property
    def live_players(self) -> tuple[ReplicaPlayer, ...]:
        return tuple(player for player in self.players if player.alive)

    @property
    def team_center(self) -> Vector2:
        live = self.live_players
        return sum((p.position for p in live), Vector2()) / len(live) if live else self.player.position

    @property
    def alive_enemy_count(self) -> int:
        return len(self.enemies)

    @property
    def barrel_max_health(self) -> float:
        return Barrels.max_health(self.director, self.coop)

    def barrel_health(self, obstacle: ObstacleDef) -> float:
        return max(0.0, self.barrel_max_health - self.barrel_damage.get(obstacle.key, 0.0))

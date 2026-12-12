"""A live enemy and its current AI state."""
from __future__ import annotations

from dataclasses import dataclass, field

from pygame import Vector2

from boxhead.game.enemies.definitions import BASIC, RAGE_BASIC, EnemyDef
from boxhead.game.enemies.states import (
    AttackState, ChaseState, DeadState, EnemyState, PrepareRangedState, Target,
)
from boxhead.game.weapons.projectile import Projectile


@dataclass(eq=False)
class Enemy:
    id: int
    definition: EnemyDef
    position: Vector2
    health: float
    speed: float
    steer_degrees: float = 0.0
    orientation: Vector2 = field(default_factory=lambda: Vector2(0, 1))
    alive: bool = True
    damage_multiplier: float = 1.0
    reward_multiplier: float = 1.0
    xp_reward_multiplier: float = 1.0
    timing_multiplier: float = 1.0
    damage_cap_fraction: float | None = None
    is_elite: bool = False
    is_prismatic: bool = False
    is_empowered: bool = False
    lethal_attacks: bool = False
    death_age: float = 0.0
    steering: Vector2 | None = field(default=None, repr=False)
    can_see: bool = True
    pattern_phase: float = 0.0  # rotação (graus) da próxima rajada em anel
    # Projéteis acabados de disparar; o `Match` recolhe-os (o inimigo não conhece o mundo).
    outbox: list[Projectile] = field(default_factory=list, init=False, repr=False)
    _state: EnemyState = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.max_health = self.health
        self._state = ChaseState()
        self._state.enter(self)

    def empower(self, speed_cap: float) -> bool:
        """Permanent one-time RAGE; retains IDs, state, health ratio and variant tags."""
        if not self.alive or self.is_empowered or self.definition is not BASIC:
            return False
        self.is_empowered = True
        self.definition = RAGE_BASIC
        self.health *= 2
        self.max_health *= 2
        self.damage_multiplier *= 2
        self.timing_multiplier *= .5
        self.speed = min(speed_cap, self.speed * 1.30)
        self.reward_multiplier *= 2
        return True

    @property
    def radius(self) -> float:
        return self.definition.radius

    @property
    def state_name(self) -> str:
        return self._state.name

    @property
    def visual(self) -> str:
        """Animação a mostrar: walk, attack, prepare ou shoot."""
        return self._state.visual

    @property
    def windup_progress(self) -> float:
        """0..1 enquanto prepara um ataque, 0 nos restantes estados."""
        return self._state.progress

    @property
    def is_boss(self) -> bool:
        return self.definition.is_boss

    @property
    def windup(self) -> float:
        return self.definition.windup * self.timing_multiplier

    @property
    def recovery(self) -> float:
        return self.definition.recovery * self.timing_multiplier

    def reach(self, target: Target) -> float:
        """Distância entre centros a partir da qual está encostado ao alvo."""
        return self.radius + target.radius + self.definition.attack_range

    def in_attack_range(self, target: Target, distance: float) -> bool:
        ranged = self.definition.ranged
        limit = ranged.engage_range if ranged else self.reach(target)
        return self.can_see and distance <= limit

    def start_attack(self) -> EnemyState:
        return PrepareRangedState() if self.definition.ranged else AttackState()

    def update(self, dt: float, target: Target) -> None:
        if not self.alive:
            return
        next_state = self._state.update(self, dt, target)
        if next_state is not None:
            self.change_state(next_state)

    def change_state(self, state: EnemyState) -> None:
        self._state.exit(self)
        self._state = state
        self._state.enter(self)

    def take_damage(self, amount: float) -> bool:
        """Aplica dano; devolve True apenas na transição vivo → morto (uma só vez)."""
        if not self.alive:
            return False
        self.health -= amount
        if self.health <= 0:
            self.alive = False
            self.change_state(DeadState())
            return True
        return False

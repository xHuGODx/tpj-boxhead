"""Enemy movement, attacks and recovery state machine."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol, TYPE_CHECKING

from pygame import Vector2

from boxhead.game.enemies.definitions import RED
from boxhead.game.weapons.projectile import Projectile

if TYPE_CHECKING:
    from boxhead.game.enemies.enemy import Enemy

MUZZLE_GAP = 6


class Target(Protocol):
    """O que o inimigo precisa de saber do alvo; evita depender de `Player`."""

    position: Vector2
    radius: float
    max_health: float

    def take_damage(self, amount: float) -> None: ...


class EnemyState(ABC):
    name = "state"
    visual = "walk"
    progress = 0.0

    def enter(self, enemy: Enemy) -> None:
        pass

    def exit(self, enemy: Enemy) -> None:
        pass

    @abstractmethod
    def update(self, enemy: Enemy, dt: float, target: Target) -> EnemyState | None:
        """Devolve a transição, sem conhecer mundo, SDL ou sprites."""


class ChaseState(EnemyState):
    name = "chase"

    def update(self, enemy, dt, target):
        offset = target.position-enemy.position
        if enemy.in_attack_range(target, offset.length()):
            return enemy.start_attack()
        direction = enemy.steering
        if direction is None:
            direction = offset.normalize() if offset.length_squared() else Vector2()
        enemy.position += direction*enemy.speed*dt
        if direction.length_squared():
            enemy.orientation = Vector2(direction)
        return None


class RecoveryState(EnemyState):
    name = "recovery"
    visual = "recover"

    def enter(self, enemy):
        self.elapsed = 0.0

    def update(self, enemy, dt, target):
        self.elapsed += dt
        return ChaseState() if self.elapsed >= enemy.recovery else None


class AttackState(EnemyState):
    name = "attack"
    visual = "attack"

    def enter(self, enemy):
        self.elapsed = 0.0

    def update(self, enemy, dt, target):
        offset = target.position-enemy.position
        if offset.length_squared():
            enemy.orientation = offset.normalize()
        self.elapsed += dt
        if self.elapsed >= enemy.windup:
            if enemy.can_see and offset.length() <= enemy.reach(target)+enemy.definition.strike_leeway:
                damage = enemy.definition.contact_damage * enemy.damage_multiplier
                if enemy.lethal_attacks:
                    damage = target.max_health
                elif enemy.damage_cap_fraction is not None:
                    damage = min(damage, target.max_health * enemy.damage_cap_fraction)
                target.take_damage(damage)
            return RecoveryState()
        return None


class PrepareRangedState(EnemyState):
    name = "prepare"
    visual = "prepare"

    def enter(self, enemy):
        self.elapsed = 0.0
        self.windup = enemy.windup

    @property
    def progress(self):
        return min(1.0,self.elapsed/self.windup)

    def update(self, enemy, dt, target):
        if not enemy.can_see:
            return ChaseState()
        offset=target.position-enemy.position
        if offset.length_squared():
            enemy.orientation=offset.normalize()
        self.elapsed+=dt
        return RangedAttackState() if self.elapsed >= self.windup else None


class RangedAttackState(EnemyState):
    name = "shoot"
    visual = "shoot"

    def enter(self, enemy):
        self.elapsed=0.0
        attack=enemy.definition.ranged
        if attack is None or not enemy.alive:
            return
        if attack.ring:
            step=360/attack.projectiles
            directions=[Vector2(1,0).rotate(enemy.pattern_phase+i*step) for i in range(attack.projectiles)]
            enemy.pattern_phase+=step/2
        else:
            directions=[Vector2(enemy.orientation)]
        for direction in directions:
            enemy.outbox.append(Projectile(
                position=enemy.position+direction*(enemy.radius+MUZZLE_GAP),
                velocity=direction*attack.projectile_speed,
                damage=attack.damage*enemy.damage_multiplier,
                radius=attack.projectile_radius, range_left=attack.projectile_range,
                color=attack.color, hostile=True, owner_id=enemy.id,
                sprite_key=("projectiles/boss_projectile.png" if attack.ring
                            else "projectiles/enemy_fireball.png"),
                damage_cap_fraction=enemy.damage_cap_fraction,
                lethal=enemy.lethal_attacks,
                empowers_basic=enemy.definition is RED,
            ))

    def update(self, enemy, dt, target):
        self.elapsed+=dt
        return RecoveryState() if self.elapsed >= 0.15 else None


class DeadState(EnemyState):
    name = "dead"
    visual = "death"

    def enter(self, enemy):
        enemy.outbox.clear()

    def update(self, enemy, dt, target):
        return None

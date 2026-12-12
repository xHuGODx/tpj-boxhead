"""Jogador: posição, orientação persistente, vida e armas com cooldown próprio.

Os valores efetivos (velocidade, vida máxima, armas) são derivados da base e dos
`Modifiers` atuais; a base nunca é alterada.
"""

from __future__ import annotations

from dataclasses import InitVar, dataclass, field

from pygame import Vector2

from boxhead.core.commands import Command, Move, SwitchWeapon
from boxhead.game.augments.attributes import Modifiers, derive_weapon
from boxhead.game.weapons.definitions import WEAPONS, WeaponDef
from boxhead.game.weapons.arsenal import Arsenal

SPEED = 220.0
RADIUS = 24
MAX_HEALTH = 100
BASE_ATTACK_DAMAGE = 100.0
BASE_ATTACK_SPEED = 1.0


class PlayerMetrics:
    """Derived stats shared by the authoritative player and its network read model."""

    modifiers: Modifiers
    health: float
    temporary_move: float
    temporary_as: float
    revivals_used: int

    @property
    def attack_damage(self) -> float:
        return (BASE_ATTACK_DAMAGE + self.modifiers.attack_damage_bonus) * (1 + .15 * self.modifiers.siege_stacks)

    @property
    def attack_speed(self) -> float:
        movement = self.modifiers.speed_multiplier - 1 + self.temporary_move
        conversion = .5 * movement if self.modifiers.slipstream_feed else 0
        return BASE_ATTACK_SPEED + self.modifiers.attack_speed_bonus + self.temporary_as + conversion

    @property
    def size_multiplier(self) -> float:
        return 1 + .05 * self.modifiers.siege_stacks

    @property
    def crit_multiplier(self) -> float:
        return 2 + self.modifiers.crit_damage_bonus + .5 * max(0, self.modifiers.crit_chance - 1)

    @property
    def revivals_left(self) -> int:
        return max(0, self.modifiers.last_spark - self.revivals_used)

    @property
    def radius(self) -> float:
        return RADIUS * self.size_multiplier

    @property
    def max_health(self) -> float:
        return (MAX_HEALTH + self.modifiers.max_health_bonus) * (1 + .30 * self.modifiers.siege_stacks)

    @property
    def speed(self) -> float:
        return SPEED * max(0.1, self.modifiers.speed_multiplier + self.temporary_move)

    @property
    def alive(self) -> bool:
        return self.health > 0

@dataclass
class Player(PlayerMetrics):
    position: Vector2 = field(default_factory=lambda: Vector2(0, 0))
    orientation: Vector2 = field(default_factory=lambda: Vector2(0, 1))
    health: float = MAX_HEALTH
    weapon_slot: InitVar[int] = 0
    weapons: tuple[WeaponDef, ...] = WEAPONS  # definições base, partilhadas e imutáveis
    modifiers: Modifiers = field(default_factory=Modifiers)
    owned_weapons: tuple[str, ...] = ("Pistol",)
    temporary_move: float = 0.0
    temporary_as: float = 0.0
    revivals_used: int = 0
    arsenal: Arsenal = field(init=False)

    def __post_init__(self, weapon_slot: int) -> None:
        if self.weapons[weapon_slot].name not in self.owned_weapons:
            weapon_slot = next(i for i, weapon in enumerate(self.weapons)
                               if weapon.name in self.owned_weapons)
        selected = self.weapons[weapon_slot].name
        self.arsenal = Arsenal(self.weapons, (selected,), selected_slot=weapon_slot)
        self.health = min(self.health, self.max_health)

    @property
    def selected_slot(self) -> int:
        return self.arsenal.selected_slot

    def set_modifiers(self, modifiers: Modifiers) -> None:
        """Aplica novos modificadores (sempre calculados a partir da base da partida).

        Subir a vida máxima cura o mesmo valor; descer nunca deixa a vida acima do máximo.
        """
        old_max = self.max_health
        self.modifiers = modifiers
        self.health = min(self.max_health, self.health + max(0.0, self.max_health - old_max))

    @property
    def weapon(self) -> WeaponDef:
        """Arma ativa, já com os modificadores aplicados."""
        base = self.arsenal.selected_weapon
        return derive_weapon(base, self.modifiers.for_weapon(base.name),
                             self.attack_damage, self.attack_speed)

    @property
    def ammo(self) -> int:
        return self.arsenal.ammo(self.arsenal.selected_weapon.name)

    @property
    def available_weapons(self) -> tuple[WeaponDef, ...]:
        return tuple(w for w in self.weapons if self.arsenal.is_unlocked(w.name))

    @property
    def cooldown_ratio(self) -> float:
        return min(1.0, self.arsenal.remaining_cooldown() / self.weapon.cooldown)

    def take_damage(self, amount: float) -> None:
        if self.alive:
            self.health = max(0.0, self.health - amount)

    def apply(self, command: Command, dt: float) -> None:
        if isinstance(command, Move) and command.direction.length_squared() > 0:
            direction = command.direction.normalize()
            self.position += direction * self.speed * dt
            self.orientation = direction
        elif isinstance(command, SwitchWeapon):
            self.arsenal.select(command.slot)

    def try_fire(self) -> WeaponDef | None:
        if not self.alive or not self.arsenal.can_fire():
            return None
        weapon = self.weapon
        return weapon if self.arsenal.try_fire(weapon) else None

    def update(self, dt: float) -> None:
        regen = self.modifiers.regen_per_second
        if regen > 0 and self.alive:
            self.health = min(self.max_health, self.health + regen * dt)

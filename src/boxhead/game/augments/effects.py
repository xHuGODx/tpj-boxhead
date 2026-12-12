"""Stat modifiers and component grants defined by individual augments."""
from dataclasses import dataclass
from typing import Protocol

from boxhead.game.augments.attributes import Modifiers
from boxhead.game.augments.behaviors import BEHAVIOR_TYPES

class Effect(Protocol):
    """Altera `Modifiers` uma vez por acumulação do augment."""

    def apply(self, modifiers: Modifiers) -> None: ...




@dataclass(frozen=True)
class StatBonus:
    field: str
    amount: float | int

    def apply(self, modifiers: Modifiers) -> None:
        setattr(modifiers, self.field, getattr(modifiers, self.field) + self.amount)


@dataclass(frozen=True)
class AttackDamage:
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.attack_damage_bonus += self.amount


@dataclass(frozen=True)
class AttackSpeed:
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.attack_speed_bonus += self.amount


@dataclass(frozen=True)
class WeaponDamage:
    weapon: str
    amount: float  # fração: 0,20 = +20 %

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.weapon(self.weapon).damage_multiplier += self.amount


@dataclass(frozen=True)
class WeaponFireRate:
    weapon: str
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.weapon(self.weapon).fire_rate_multiplier += self.amount


@dataclass(frozen=True)
class WeaponPellets:
    weapon: str
    count: int

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.weapon(self.weapon).extra_pellets += self.count


@dataclass(frozen=True)
class WeaponRange:
    weapon: str
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.weapon(self.weapon).range_multiplier += self.amount


@dataclass(frozen=True)
class MaxHealth:
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.max_health_bonus += self.amount


@dataclass(frozen=True)
class MoveSpeed:
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.speed_multiplier += self.amount


@dataclass(frozen=True)
class Regeneration:
    per_second: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.regen_per_second += self.per_second


@dataclass(frozen=True)
class XpGain:
    amount: float

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.xp_gain_multiplier += self.amount


@dataclass(frozen=True)
class GrantBehavior:
    """Concede (ou melhora) um comportamento plugável; ver `behaviors.BEHAVIOR_TYPES`."""

    kind: str

    def __post_init__(self) -> None:
        if self.kind not in BEHAVIOR_TYPES:  # falha ao definir, não a meio de uma partida
            raise ValueError(f"unknown behavior: {self.kind!r}")

    def apply(self, modifiers: Modifiers) -> None:
        modifiers.behaviors[self.kind] = modifiers.behaviors.get(self.kind, 0) + 1

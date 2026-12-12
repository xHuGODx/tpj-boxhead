"""Augments: dados (catálogo) + efeitos plugáveis + sorteio de ofertas.

Um augment é só dados e um `Effect`; acrescentar comportamentos novos (os prismáticos
de #15) é acrescentar uma classe `Effect` e uma entrada no catálogo, sem tocar no
jogador nem nas armas e sem cadeias de `if augment_id == ...`.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Protocol

from boxhead.game.augments.attributes import Modifiers
from boxhead.game.weapons.definitions import WEAPONS
from boxhead.game.augments.behaviors import BEHAVIOR_TYPES


class Rarity(Enum):
    GRAY = "gray"  # atributos de uma arma
    GOLD = "gold"  # atributos mais fortes da personagem
    PRISMATIC = "prismatic"  # mecânicas distintas (#15)


class Effect(Protocol):
    """Altera `Modifiers` uma vez por acumulação do augment."""

    def apply(self, modifiers: Modifiers) -> None: ...


# --- efeitos -----------------------------------------------------------------------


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


# --- definições --------------------------------------------------------------------


@dataclass(frozen=True)
class Augment:
    id: str
    name: str
    description: str
    rarity: Rarity
    effect: Effect
    max_stacks: int = 1  # legacy catalog metadata; stacking is unlimited
    weapon: str | None = None  # só é oferecido se a arma estiver disponível
    requires: tuple[str, ...] = ()  # ids que o jogador já tem de possuir
    incompatible_with: tuple[str, ...] = ()  # ids que impedem a oferta


def _gray(id: str, weapon: str, name: str, description: str, effect: Effect, max_stacks: int, **kw):
    return Augment(
        id, f"{weapon}: {name}", description, Rarity.GRAY, effect, max_stacks, weapon, **kw
    )


def _gold(id: str, name: str, description: str, effect: Effect, max_stacks: int, **kw):
    return Augment(id, name, description, Rarity.GOLD, effect, max_stacks, **kw)


AUGMENTS: tuple[Augment, ...] = (
    Augment("rupture_rounds", "Rupture Rounds", "Main bullet impacts explode: 10% AD damage/stack; +10 radius/extra stack", Rarity.PRISMATIC, StatBonus("rupture_rounds", 1)),
    _gold("crit_chance", "Precision", "+15 percentage points of critical chance", StatBonus("crit_chance", .15), 1),
    _gold("crit_damage", "Dead Center", "+0.15 critical damage multiplier", StatBonus("crit_damage_bonus", .15), 1),
    _gold("blast_bloom", "Blast Bloom", "+20% explosion radius (not barrels)", StatBonus("blast_radius_bonus", .20), 1),
    Augment("split_chamber", "Split Chamber", "+1 projectile count: multiplies the full salvo", Rarity.PRISMATIC, StatBonus("projectile_count", 1)),
    Augment("ember_rounds", "Ember Rounds", "Hits burn for 3s: 2% AD damage/s per stack", Rarity.PRISMATIC, StatBonus("ember_rounds", 1)),
    Augment("slipstream_feed", "Slipstream Feed", "Hits: +0.5% movement/stack for 5s; half bonus movement becomes AS", Rarity.PRISMATIC, StatBonus("slipstream_feed", 1)),
    Augment("last_spark", "Last Spark", "+1 revival at 50% health, no invulnerability", Rarity.PRISMATIC, StatBonus("last_spark", 1)),
    Augment("siege_frame", "Siege Frame", "+30% max health, +15% AD, +5% size per stack", Rarity.PRISMATIC, StatBonus("siege_stacks", 1)),
    Augment("redline", "Redline", "Critical hits: +0.02 AS/stack for 4s, stacking", Rarity.PRISMATIC, StatBonus("redline", 1)),
    Augment("aftershot", "Aftershot", "Repeat salvo at 40% damage after 0.2s (+1 echo/stack)", Rarity.PRISMATIC, StatBonus("aftershot", 1)),
    # Cinzentos: atributos de uma arma.
    _gray("pistol_damage", "Pistol", "Heavy Rounds", "+20% damage", WeaponDamage("Pistol", 0.20), 5),
    _gray(
        "pistol_rate", "Pistol", "Hair Trigger", "+15% fire rate", WeaponFireRate("Pistol", 0.15), 5
    ),
    _gray(
        "shotgun_pellets", "Shotgun", "Extra Pellet", "+1 pellet", WeaponPellets("Shotgun", 1), 4
    ),
    _gray("shotgun_damage", "Shotgun", "Slug Load", "+15% damage", WeaponDamage("Shotgun", 0.15), 5),
    _gray(
        "shotgun_rate",
        "Shotgun",
        "Pump Action",
        "+15% fire rate",
        WeaponFireRate("Shotgun", 0.15),
        4,
    ),
    _gray("smg_rate", "SMG", "Overclock", "+12% fire rate", WeaponFireRate("SMG", 0.12), 5),
    _gray("smg_damage", "SMG", "Hot Loads", "+15% damage", WeaponDamage("SMG", 0.15), 5),
    _gray("pistol_range", "Pistol", "Long Barrel", "+20% range", WeaponRange("Pistol", 0.20), 4),
    _gray("smg_range", "SMG", "Extended Barrel", "+15% range", WeaponRange("SMG", 0.15), 4),
    # Dourados: atributos mais fortes da personagem.
    _gold("attack_damage", "Attack Damage", "+20 AD for all weapons", AttackDamage(20), 1),
    _gold("attack_speed", "Attack Speed", "+15% base attack speed for all weapons", AttackSpeed(0.15), 1),
    _gold("vitality", "Vitality", "+25 max health", MaxHealth(25), 4),
    _gold("swift", "Swift", "+12% movement speed", MoveSpeed(0.12), 4),
    _gold("regeneration", "Regeneration", "+1.5 health/s", Regeneration(1.5), 3),
    _gold("quick_learner", "Quick Learner", "+15% XP", XpGain(0.15), 4),
    _gold(
        "juggernaut",
        "Juggernaut",
        "+60 max health (excludes Sprinter)",
        MaxHealth(60),
        1,
        incompatible_with=("sprinter",),
    ),
    _gold(
        "sprinter",
        "Sprinter",
        "+25% movement speed (excludes Juggernaut)",
        MoveSpeed(0.25),
        1,
        incompatible_with=("juggernaut",),
    ),
    # Prismáticos: mecânicas distintas, concedidas como comportamentos plugáveis.
    Augment(
        "ricochet",
        "Ricochet",
        "Bullets bounce to the nearest enemy (+1 bounce per stack)",
        Rarity.PRISMATIC,
        GrantBehavior("ricochet"),
        3,
    ),
    Augment(
        "chain_reaction",
        "Chain Reaction",
        "Enemies explode on death, damaging nearby enemies (more radius and damage per stack)",
        Rarity.PRISMATIC,
        GrantBehavior("chain_reaction"),
        3,
    ),
    Augment(
        "orbitals",
        "Orbital Satellites",
        "Satellites orbit you and damage enemies on contact (+1 satellite per stack)",
        Rarity.PRISMATIC,
        GrantBehavior("orbitals"),
        3,
    ),
)

def validate_catalog(catalog: Sequence[Augment]) -> None:
    by_id = {a.id: a for a in catalog}
    if len(by_id) != len(catalog):
        raise ValueError("duplicate augment IDs")
    known_weapons = {weapon.name for weapon in WEAPONS}
    for augment in catalog:
        if augment.weapon is not None and augment.weapon not in known_weapons:
            raise ValueError(f"unknown weapon: {augment.weapon}")
        if getattr(augment.effect, "weapon", augment.weapon) != augment.weapon:
            raise ValueError(f"effect weapon does not match target: {augment.id}")
        if any(not isinstance(value, str) or not value
               for value in (augment.id, augment.name, augment.description)):
            raise ValueError("augment missing an ID or description")
        if not isinstance(augment.rarity, Rarity) or not callable(getattr(augment.effect, "apply", None)):
            raise ValueError(f"invalid rarity/effect: {augment.id}")
        if isinstance(augment.max_stacks, bool) or not isinstance(augment.max_stacks, int) or augment.max_stacks <= 0:
            raise ValueError(f"invalid stack limit: {augment.id}")
        if augment.rarity is Rarity.GRAY and not augment.weapon:
            raise ValueError(f"gray augment missing a weapon: {augment.id}")
        if augment.rarity is not Rarity.GRAY and augment.weapon is not None:
            raise ValueError(f"player augment targets a weapon: {augment.id}")
        refs = (*augment.requires, *augment.incompatible_with)
        if augment.id in refs or any(ref not in by_id for ref in refs):
            raise ValueError(f"invalid reference: {augment.id}")
        if set(augment.requires) & set(augment.incompatible_with):
            raise ValueError(f"incompatible prerequisite: {augment.id}")
    visited, visiting = set(), set()
    def visit(key):
        if key in visiting:
            raise ValueError("cycle in prerequisites")
        if key in visited:
            return
        visiting.add(key)
        for required in by_id[key].requires:
            visit(required)
        visiting.remove(key)
        visited.add(key)
    for key in by_id:
        visit(key)


validate_catalog(AUGMENTS)
AUGMENTS_BY_ID: dict[str, Augment] = {a.id: a for a in AUGMENTS}


# --- inventário da partida ---------------------------------------------------------


class AugmentInventory:
    """Augments adquiridos nesta partida e os `Modifiers` que resultam deles.

    Os modificadores são sempre recalculados a partir de `base` (a base da partida,
    onde a loja vai aplicar as melhorias permanentes), por isso adquirir um augment
    nunca volta a aplicar efeitos já aplicados.
    """

    def __init__(self, base: Modifiers | None = None) -> None:
        self._base = copy.deepcopy(base) if base is not None else Modifiers()
        # Guarda os próprios `Augment` (não só ids): funciona com augments fora do catálogo
        # global, como os prismáticos de #15 ou os definidos em testes.
        self._owned: dict[str, tuple[Augment, int]] = {}
        self._modifiers = self._compute()

    @property
    def modifiers(self) -> Modifiers:
        return self._modifiers

    def stacks(self, augment_id: str) -> int:
        entry = self._owned.get(augment_id)
        return entry[1] if entry else 0

    def owned(self) -> Iterator[tuple[Augment, int]]:
        """Por ordem de aquisição."""
        yield from self._owned.values()

    def is_eligible(self, augment: Augment, available_weapons: Iterable[str], *,
                    ignore_stack_limit: bool = False) -> bool:
        if augment.weapon is not None and augment.weapon not in set(available_weapons):
            return False
        if any(self.stacks(required) == 0 for required in augment.requires):
            return False
        if any(self.stacks(other) > 0 for other in augment.incompatible_with):
            return False
        return not any(augment.id in owned.incompatible_with for owned, _ in self.owned())

    def add(self, augment: Augment, available_weapons: Iterable[str], *,
            ignore_stack_limit: bool = False) -> None:
        if not self.is_eligible(augment, available_weapons, ignore_stack_limit=ignore_stack_limit):
            raise ValueError(f"ineligible augment: {augment.id}")
        candidate = dict(self._owned)
        candidate[augment.id] = (augment, self.stacks(augment.id) + 1)
        modifiers = self._compute(candidate)
        self._owned = candidate
        self._modifiers = modifiers

    def _compute(self, owned=None) -> Modifiers:
        modifiers = copy.deepcopy(self._base)
        entries = self._owned if owned is None else owned
        for augment, stacks in entries.values():
            for _ in range(stacks):
                augment.effect.apply(modifiers)
        return modifiers


# --- oferta ------------------------------------------------------------------------


@dataclass(frozen=True)
class OfferConfig:
    """Probabilidades iniciais (propostas, ajustáveis com playtests): 60/30/10."""

    weights: tuple[tuple[Rarity, float], ...] = (
        (Rarity.GRAY, 60),
        (Rarity.GOLD, 30),
        (Rarity.PRISMATIC, 10),
    )
    size: int = 3
    # Se a raridade sorteada não tiver opções suficientes, tenta estas por ordem.
    fallback: tuple[tuple[Rarity, tuple[Rarity, ...]], ...] = (
        (Rarity.GRAY, (Rarity.GOLD, Rarity.PRISMATIC)),
        (Rarity.GOLD, (Rarity.GRAY, Rarity.PRISMATIC)),
        (Rarity.PRISMATIC, (Rarity.GOLD, Rarity.GRAY)),
    )

    def __post_init__(self) -> None:
        if isinstance(self.size, bool) or not isinstance(self.size, int) or not 1 <= self.size <= 3:
            raise ValueError("an offer must contain one to three choices")
        keys = [r for r, _ in self.weights]
        values = [w for _, w in self.weights]
        if (not keys or len(set(keys)) != len(keys)
                or any(not isinstance(r, Rarity) for r in keys)
                or any(not isinstance(w, (int, float)) or isinstance(w, bool)
                       or not isfinite(w) or w < 0 for w in values)
                or not isfinite(sum(values)) or sum(values) <= 0):
            raise ValueError("invalid rarity weights")
        fallback_keys = [r for r, _ in self.fallback]
        if len(set(fallback_keys)) != len(fallback_keys):
            raise ValueError("duplicate fallback chains")
        for rarity, chain in self.fallback:
            if (not isinstance(rarity, Rarity) or rarity in chain or len(set(chain)) != len(chain)
                    or any(not isinstance(r, Rarity) for r in chain)):
                raise ValueError("invalid fallback chain")


DEFAULT_OFFER = OfferConfig()


@dataclass(frozen=True)
class Offer:
    choices: tuple[Augment, ...]
    rolled: Rarity  # raridade sorteada
    used: Rarity | None  # raridade realmente usada; None = oferta mista (fallback final)


def draw_weapon_offer(
    catalog: Sequence[Augment], inventory: AugmentInventory,
    available_weapons: Iterable[str], weapon: str, rng: random.Random,
) -> Offer:
    """Bónus de ronda: só a arma do golpe final.

    Todos os augments podem acumular sem limite, incluindo nos level-ups.
    """
    weapons = tuple(available_weapons)
    pool = [augment for augment in catalog
            if augment.weapon == weapon and augment.rarity is Rarity.GRAY
            and inventory.is_eligible(augment, weapons, ignore_stack_limit=True)]
    return Offer(tuple(rng.sample(pool, min(3, len(pool)))), Rarity.GRAY, Rarity.GRAY)


def draw_prismatic_offer(
    catalog: Sequence[Augment], inventory: AugmentInventory,
    available_weapons: Iterable[str], rng: random.Random,
) -> Offer:
    """Guaranteed purple reward; bonus stacks remain available in endless runs."""
    weapons = tuple(available_weapons)
    pool = [augment for augment in catalog
            if augment.rarity is Rarity.PRISMATIC
            and inventory.is_eligible(augment, weapons, ignore_stack_limit=True)]
    return Offer(tuple(rng.sample(pool, min(3, len(pool)))),
                 Rarity.PRISMATIC, Rarity.PRISMATIC)


def draw_offer(
    catalog: Sequence[Augment],
    inventory: AugmentInventory,
    available_weapons: Iterable[str],
    rng: random.Random,
    config: OfferConfig = DEFAULT_OFFER,
) -> Offer:
    """Sorteia uma raridade e apresenta `size` augments distintos dessa raridade.

    Fallback, por ordem:
      1. a raridade sorteada, se tiver `size` opções elegíveis;
      2. a primeira raridade da sua cadeia de fallback com `size` opções;
      3. oferta mista: as opções elegíveis disponíveis, a começar pela raridade sorteada
         e seguindo a cadeia, até `size`;
      4. sem nenhuma opção elegível: oferta vazia (quem chama dispensa a escolha).
    Nunca devolve uma escolha impossível, nem repetidos.
    """
    validate_catalog(catalog)
    weapons = tuple(available_weapons)
    by_rarity: dict[Rarity, list[Augment]] = {r: [] for r in Rarity}
    for augment in catalog:
        if inventory.is_eligible(augment, weapons):
            by_rarity[augment.rarity].append(augment)

    rarities = [r for r, _ in config.weights]
    rolled = rng.choices(rarities, weights=[w for _, w in config.weights])[0]
    order = [rolled, *dict(config.fallback).get(rolled, ())]

    for rarity in order:
        pool = by_rarity[rarity]
        if len(pool) >= config.size:
            return Offer(tuple(rng.sample(pool, config.size)), rolled, rarity)

    choices: list[Augment] = []
    for rarity in order:
        pool = list(by_rarity[rarity])
        rng.shuffle(pool)
        choices.extend(pool[: config.size - len(choices)])
        if len(choices) == config.size:
            break
    return Offer(tuple(choices), rolled, None)


__all__ = [
    "AUGMENTS",
    "AUGMENTS_BY_ID",
    "DEFAULT_OFFER",
    "Augment",
    "AugmentInventory",
    "Effect",
    "Offer",
    "OfferConfig",
    "Rarity",
    "draw_offer",
    "draw_prismatic_offer",
    "draw_weapon_offer",
]

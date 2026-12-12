"""Augment definitions and catalogue validation."""
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from boxhead.game.augments.effects import (
    AttackDamage, AttackSpeed, Effect, GrantBehavior, MaxHealth, MoveSpeed,
    Regeneration, StatBonus, WeaponDamage, WeaponFireRate, WeaponPellets, WeaponRange, XpGain,
)
from boxhead.game.weapons.definitions import WEAPONS

class Rarity(Enum):
    GRAY = "gray"  # atributos de uma arma
    GOLD = "gold"  # atributos mais fortes da personagem
    PRISMATIC = "prismatic"  # mecânicas distintas (#15)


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

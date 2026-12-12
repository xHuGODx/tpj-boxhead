"""Immutable enemy types and attack parameters."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class RangedAttack:
    """Parâmetros do ataque à distância; ausentes nos inimigos corpo a corpo."""

    damage: int
    projectile_speed: float
    projectile_range: float
    projectile_radius: float
    engage_range: float  # distância entre centros a que pára e prepara o disparo
    color: tuple[int, int, int] = (255, 110, 70)
    projectiles: int = 1  # por disparo
    ring: bool = False  # True: espalha os projéteis em círculo, em vez de apontar ao jogador


@dataclass(frozen=True)
class EnemyDef:
    """Type Object: valores partilhados por todos os inimigos deste tipo."""

    name: str
    max_health: float
    speed: float
    radius: float
    contact_damage: int
    attack_range: float  # folga entre os círculos para começar a atacar corpo a corpo
    windup: float  # preparação visível antes de o golpe/disparo
    recovery: float  # pausa depois do golpe/disparo
    xp_reward: int
    coin_reward: int
    sprite_prefix: str
    strike_leeway: float = 10.0  # o golpe ainda acerta se o jogador recuar um pouco
    ranged: RangedAttack | None = None
    # Animação visual → sufixo do ficheiro (`<prefix>_<sufixo>.png`).
    animations: tuple[tuple[str, str], ...] = (("walk", "walk"), ("attack", "attack"), ("recover", "idle"), ("death", "death"))
    is_boss: bool = False


BASIC = EnemyDef(
    name="Basic",
    max_health=50,
    speed=95,
    radius=22,
    contact_damage=10,
    attack_range=8,
    windup=0.35,
    recovery=0.6,
    xp_reward=10,
    coin_reward=1,
    sprite_prefix="enemies/enemy_basic",
)

RAGE_BASIC = replace(BASIC, name="Rage Basic", sprite_prefix="rage/enemy_rage")


RED = EnemyDef(
    name="Red",
    max_health=120,
    speed=75,
    radius=24,
    contact_damage=0,
    attack_range=0,
    windup=0.7,  # preparação longa e visível: dá tempo para desviar
    recovery=1.1,
    xp_reward=25,
    coin_reward=3,
    sprite_prefix="enemies/enemy_red",
    ranged=RangedAttack(
        damage=12,
        projectile_speed=380,
        projectile_range=700,
        projectile_radius=7,
        engage_range=420,
    ),
    animations=(("walk", "walk"), ("prepare", "prepare"), ("shoot", "shoot"), ("recover", "idle"), ("death", "death")),
)


BOSS = EnemyDef(
    name="Boss",
    max_health=900,
    speed=60,
    radius=56,
    contact_damage=0,
    attack_range=0,
    windup=1.0,  # preparação longa: o anel de aviso cresce até ao disparo
    recovery=1.5,  # janela de vulnerabilidade entre rajadas
    xp_reward=200,
    coin_reward=30,
    sprite_prefix="bosses/boss_01",
    ranged=RangedAttack(
        damage=15,
        projectile_speed=300,
        projectile_range=700,
        projectile_radius=9,
        engage_range=380,
        color=(190, 90, 255),
        projectiles=14,
        ring=True,
    ),
    animations=(("walk", "walk"), ("prepare", "prepare"), ("shoot", "attack"), ("recover", "idle"), ("death", "death")),
    is_boss=True,
)

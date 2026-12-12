
"""Create a salvo and apply per-shot weapon effects in firing order."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from pygame import Vector2

from boxhead.game.weapons.definitions import WeaponDef
from boxhead.game.weapons.effects import (
    PARALLEL_SPACING, ROUND_BLAST_AD_RATIO, ROUND_BLAST_RADIUS, ROUND_BLAST_RADIUS_PER_STACK,
)
from boxhead.game.weapons.projectile import Projectile

if TYPE_CHECKING:
    from boxhead.game.match import Match

MUZZLE_GAP = 6


def fire_salvo(
    match: Match, weapon: WeaponDef, fired_at: float | None = None,
    travel_dt: float | None = None, player_index: int = 0,
) -> None:
    runner = match.runners[player_index]
    p = runner.player
    origin = p.position + p.orientation * (p.radius + MUZZLE_GAP)
    match._emit_sound(f"shot_{weapon.name.lower()}", origin)
    half_cone = weapon.spread_degrees / 2
    count = weapon.pellets * p.modifiers.projectile_count
    templates = []
    parallel_angle = match.rng.uniform(-half_cone, half_cone) if half_cone else 0.0
    for index in range(count):
        angle = (match.rng.uniform(-half_cone, half_cone)
                 if weapon.name == "Shotgun" else parallel_angle)
        direction = p.orientation.rotate(angle)
        offset = (p.orientation.rotate(90) * ((index - (count-1)/2) * PARALLEL_SPACING)
                  if weapon.name != "Shotgun" else Vector2())
        projectile = Projectile(
            position=Vector2(origin + offset),
            velocity=direction * weapon.projectile_speed,
            damage=weapon.damage,
            radius=weapon.projectile_radius,
            range_left=weapon.projectile_range,
            color=weapon.color,
            sprite_key=("projectiles/player_pellet.png" if weapon.name == "Shotgun"
                        else "projectiles/player_bullet.png"),
            weapon_name=weapon.name,
            player_index=player_index,
            blast_damage=ROUND_BLAST_AD_RATIO * p.attack_damage * p.modifiers.rupture_rounds,
            blast_radius=((ROUND_BLAST_RADIUS + ROUND_BLAST_RADIUS_PER_STACK *
                           (p.modifiers.rupture_rounds-1)) * (1+p.modifiers.blast_radius_bonus)
                          if p.modifiers.rupture_rounds else 0.0),
        )
        for behavior in runner.behaviors.values():
            behavior.on_fire(match, projectile)
        templates.append(replace(projectile, position=projectile.position - p.position, hit_ids=set()))
        if match.rng.random() < min(1, p.modifiers.crit_chance):
            projectile.critical = True
            projectile.damage *= p.crit_multiplier
            projectile.color = (255, 240, 120)
        match.emit_projectile(projectile)
        projectile.first_step = travel_dt
    runner.combat.queue_echoes(match, templates, match.elapsed if fired_at is None else fired_at)

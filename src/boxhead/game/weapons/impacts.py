
"""Swept impact resolution, muzzle cover, and splash from explosive rounds."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect, Vector2

from boxhead.game.collisions.geometry import segment_circle_hit
from boxhead.game.collisions.terrain import obstacle_hit
from boxhead.game.enemies.definitions import BASIC
from boxhead.game.enemies.enemy import Enemy
from boxhead.game.maps.definitions import ObstacleDef
from boxhead.game.player import Player, SPEED
from boxhead.game.weapons.projectile import Projectile

if TYPE_CHECKING:
    from boxhead.game.match import Match

MAX_ENEMY_RADIUS_HINT = 64


def emit_projectile(match: Match, projectile: Projectile) -> None:
    """Test muzzle offsets too, so parallel shots cannot spawn through cover."""
    start, end = match.players[projectile.player_index].position, projectile.position
    hits = [(t, o) for o in match.map.obstacles
            if (t := obstacle_hit(start, end, o, projectile.radius)) is not None]
    if hits:
        t, obstacle = min(hits, key=lambda item: item[0])
        if obstacle.is_barrel:
            match.damage_barrel(obstacle, projectile.damage, weapon_name=projectile.weapon_name, player_index=projectile.player_index)
        match.detonate_round(projectile, start + (end-start)*t)
        return
    match.projectiles.append(projectile)

def advance_projectile(match: Match, proj: Projectile, dt: float) -> None:
    if proj.first_step is not None:
        dt = min(dt, proj.first_step)
        proj.first_step = None
    start = Vector2(proj.position)
    step = proj.velocity * dt
    travel = step.length()
    if travel == 0:
        return
    if travel > proj.range_left:
        step *= proj.range_left / travel
        travel = proj.range_left
    end = start + step

    best_t, best_target = 2.0, None  # 2.0 = ainda sem acerto
    for obstacle in match.map.obstacles:
        t = obstacle_hit(start, end, obstacle, proj.radius)
        if t is not None and t < best_t:
            best_t, best_target = t, obstacle
    if proj.hostile:
        if proj.empowers_basic:
            margin = MAX_ENEMY_RADIUS_HINT + int(proj.radius)
            area = Rect(int(min(start.x,end.x))-margin, int(min(start.y,end.y))-margin,
                        int(abs(end.x-start.x))+2*margin, int(abs(end.y-start.y))+2*margin)
            for enemy in match.enemy_candidates(area):
                if not enemy.alive or enemy.is_empowered or enemy.definition is not BASIC:
                    continue
                t = segment_circle_hit(start,end,enemy.position,enemy.radius+proj.radius)
                if t is not None and t < best_t:
                    best_t,best_target = t,enemy
        for player in match.live_players:
            t = segment_circle_hit(start, end, player.position, player.radius + proj.radius)
            if t is not None and t < best_t:
                best_t, best_target = t, player
    else:
        margin = MAX_ENEMY_RADIUS_HINT + int(proj.radius)
        area = Rect(
            int(min(start.x, end.x)) - margin,
            int(min(start.y, end.y)) - margin,
            int(abs(end.x - start.x)) + 2 * margin,
            int(abs(end.y - start.y)) + 2 * margin,
        )
        for enemy in match.enemy_candidates(area):
            if not enemy.alive or enemy.id in proj.hit_ids:
                continue
            t = segment_circle_hit(start, end, enemy.position, enemy.radius + proj.radius)
            if t is not None and t < best_t:
                best_t, best_target = t, enemy

    if best_t <= 1.0:
        if isinstance(best_target, Enemy):
            if proj.hostile:
                best_target.empower(SPEED)
                proj.alive = False
                return
            hit_point = start + (end - start) * best_t
            proj.hit_ids.add(best_target.id)
            runner = match.runners[proj.player_index]
            runner.combat.hit(match, proj, best_target)
            if proj.critical:
                match.add_fx("critical", best_target.position, best_target.radius, .15)
            match.damage_enemy(best_target, proj.damage, weapon_name=proj.weapon_name, player_index=proj.player_index)
            match.detonate_round(proj, hit_point)
            continues = False  # um comportamento (Ricochet) pode manter o projétil em voo
            for behavior in tuple(runner.behaviors.values()):
                continues = behavior.on_hit(match, proj, best_target, hit_point) or continues
            if continues:
                return
        elif isinstance(best_target, ObstacleDef):
            if best_target.is_barrel:
                match.damage_barrel(best_target, proj.damage, weapon_name=proj.weapon_name, player_index=proj.player_index)
            match.detonate_round(proj, start + (end-start)*best_t)
        elif isinstance(best_target, Player):
            damage = best_target.max_health if proj.lethal else proj.damage
            if proj.damage_cap_fraction is not None and not proj.lethal:
                damage = min(damage, best_target.max_health * proj.damage_cap_fraction)
            best_target.take_damage(damage)
        proj.alive = False  # sem comportamentos, uma bala acerta no máximo num alvo
        return

    proj.position = end
    proj.range_left -= travel
    if proj.range_left <= 0 or not match.map.playable_bounds.collidepoint(end):
        proj.alive = False

def detonate_round(match: Match, projectile: Projectile, point: Vector2) -> None:
    """Primary impacts splash enemies/barrels; splash never creates another bullet proc."""
    if not projectile.primary or projectile.hostile or projectile.blast_damage <= 0:
        return
    radius = projectile.blast_radius
    match.add_fx("round_explosion", point, radius, .4)
    for enemy in tuple(match.enemies):
        if enemy.alive and enemy.position.distance_to(point) <= radius + enemy.radius:
            match.damage_enemy(enemy, projectile.blast_damage, weapon_name=projectile.weapon_name, player_index=projectile.player_index)
    for obstacle in tuple(match.map.obstacles):
        if obstacle.is_barrel and Vector2(obstacle.rect.center).distance_to(point) <= radius + obstacle.rect.width/2:
            match.damage_barrel(obstacle, projectile.blast_damage, weapon_name=projectile.weapon_name, player_index=projectile.player_index)

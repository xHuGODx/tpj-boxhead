"""Choose a live target, advance enemy AI and resolve movement contacts."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from boxhead.game.collisions.geometry import circle_circle
from boxhead.game.collisions.terrain import constrain
from boxhead.game.enemies.enemy import Enemy

if TYPE_CHECKING:
    from boxhead.game.match import Match


def update_enemy(match: Match, enemy: Enemy, dt: float) -> None:
    live = match.live_players
    if not enemy.alive or not live:
        return
    target = min(live, key=lambda player: enemy.position.distance_squared_to(player.position))
    enemy.steering = match.navigator.direction(enemy.id, enemy.position, target.position, enemy.radius)
    enemy.can_see = match.line_of_sight(enemy.position, target.position)
    was_swinging = enemy.state_name == "attack"
    enemy.update(dt, target)
    if enemy.outbox:  # disparos novos (inimigos à distância)
        match.emit_sound("boss_burst" if enemy.is_boss else "red_fireball", enemy.position)
        match.projectiles.extend(enemy.outbox)
        enemy.outbox.clear()
    elif was_swinging and enemy.state_name == "recovery":
        match.emit_sound("zombie_swing", enemy.position)
    # Separação: cada um recua metade da sobreposição; o par resolve-se em conjunto.
    r = int(enemy.radius) + 4
    x, y = int(enemy.position.x), int(enemy.position.y)
    for other in match.enemy_candidates(Rect(x - r, y - r, 2 * r, 2 * r)):
        if other is enemy or not other.alive:
            continue
        contact = circle_circle(enemy.position, enemy.radius, other.position, other.radius)
        if contact:
            enemy.position += contact.push_out * 0.5
    for player in match.live_players:
        contact = circle_circle(enemy.position, enemy.radius, player.position, player.radius)
        if contact:
            enemy.position += contact.push_out
    constrain(match.map, enemy.position, enemy.radius)

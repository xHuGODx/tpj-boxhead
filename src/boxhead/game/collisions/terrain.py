
"""Shared obstacle queries and movement constraints for the game terrain."""
from collections import deque

from pygame import Rect, Vector2

from boxhead.game.collisions.geometry import (
    Contact, circle_aabb, circle_circle, segment_circle_hit, swept_circle_aabb_hit,
)
from boxhead.game.maps.definitions import ObstacleDef
from boxhead.game.maps.terrain import Terrain

COLLISION_PASSES = 4


def _clamp_to_arena(terrain: Terrain, position: Vector2, radius: float) -> None:
    if terrain.infinite:
        return
    area = terrain.playable_bounds
    position.x = max(area.left + radius, min(position.x, area.right - radius))
    position.y = max(area.top + radius, min(position.y, area.bottom - radius))


def obstacle_contact(position: Vector2, radius: float, obstacle: ObstacleDef) -> Contact | None:
    if obstacle.circular:
        return circle_circle(
            position, radius, Vector2(obstacle.rect.center), obstacle.rect.width / 2 + radius
        )
    return circle_aabb(position, radius, obstacle.rect)


def constrain(terrain: Terrain, position: Vector2, radius: float) -> None:
    """Mantém um círculo dentro da arena e fora dos obstáculos (jogador e inimigos)."""
    _clamp_to_arena(terrain, position, radius)
    for _ in range(COLLISION_PASSES):
        moved = False
        for obstacle in terrain.obstacles:
            contact = obstacle_contact(position, radius, obstacle)
            if contact:
                position += contact.push_out
                moved = True
        if not moved:
            break
    # Um empurrão de obstáculo não pode lançar o círculo para fora da arena.
    _clamp_to_arena(terrain, position, radius)


def obstacle_hit(start: Vector2, end: Vector2, obstacle: ObstacleDef, radius: float = 0) -> float | None:
    if obstacle.circular:
        return segment_circle_hit(
            start, end, Vector2(obstacle.rect.center), obstacle.rect.width / 2 + radius
        )
    return swept_circle_aabb_hit(start, end, radius, obstacle.rect)


def _circle_inside(area: Rect, point: Vector2, radius: float) -> bool:
    return (area.left + radius <= point.x <= area.right - radius
            and area.top + radius <= point.y <= area.bottom - radius)


def clear_point(terrain: Terrain, point: Vector2, radius: float) -> bool:
    return _circle_inside(terrain.playable_bounds, point, radius) and all(
        obstacle_contact(point, radius, obstacle) is None for obstacle in terrain.obstacles
    )


def clear_segment(terrain: Terrain, start: Vector2, end: Vector2, radius: float = 0) -> bool:
    return all(obstacle_hit(start, end, obstacle, radius) is None for obstacle in terrain.obstacles)


def growth_position(terrain: Terrain, start: Vector2, old: float, new: float) -> Vector2 | None:
    """Reachable positions with the old radius; growth needs a clear new circle."""
    area = terrain.playable_bounds
    if new * 2 > min(area.width, area.height):
        return None
    if clear_point(terrain, start, new):
        return Vector2(start)
    queue = deque([(Vector2(start), (0, 0))])
    seen = {(0, 0)}
    while queue:
        point, cell = queue.popleft()
        for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
            key = cell[0]+dx, cell[1]+dy
            if key in seen:
                continue
            seen.add(key)
            nxt = start + Vector2(key)*16
            if not clear_point(terrain, nxt, old):
                continue
            if not clear_segment(terrain, point, nxt, old):
                continue
            if clear_point(terrain, nxt, new):
                return nxt
            queue.append((nxt, key))
    return None

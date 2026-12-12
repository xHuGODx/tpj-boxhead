"""Damage and chain explosions for destructible terrain barrels."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Vector2

from boxhead.game.enemies.definitions import BASIC
from boxhead.game.maps.definitions import ObstacleDef
from boxhead.game.maps.terrain import Terrain

if TYPE_CHECKING:
    from boxhead.game.match import Match

BARREL_BLAST_RADIUS = 180.0


class Barrels:
    def __init__(self, terrain: Terrain) -> None:
        self._terrain = terrain
        self._damage: dict[tuple[int, int, int], float] = {}

    def damage_entries(self):
        return self._damage.items()

    @staticmethod
    def max_health(director, coop: bool) -> float:
        multiplier = (director.config.health_multiplier(max(1, director.round_number))
                      if director is not None else 1.0)
        return BASIC.max_health * multiplier * (1.5 if coop else 1)

    def health(self, obstacle: ObstacleDef, maximum: float) -> float:
        if self._terrain.was_destroyed(obstacle):
            return 0.0
        return max(0.0, maximum - self._damage.get(obstacle.key, 0.0))

    def damage(self, match: Match, obstacle: ObstacleDef, amount: float, *,
                      weapon_name: str | None = None, player_index: int = 0) -> None:
        """Destroy barrels once; process chained blasts iteratively."""
        maximum = self.max_health(match.director, match.coop)
        pending = [(obstacle, amount)]
        while pending:
            barrel, damage = pending.pop()
            if not barrel.is_barrel or self._terrain.was_destroyed(barrel):
                continue
            self._damage[barrel.key] = self._damage.get(barrel.key, 0.0) + damage
            if self.health(barrel, maximum) > 0:
                continue
            self._terrain.destroy_obstacle(barrel)
            self._damage.pop(barrel.key, None)
            match.navigator.clear()
            center = Vector2(barrel.rect.center)
            blast_damage = maximum * 2
            match.add_fx("barrel_explosion", center, BARREL_BLAST_RADIUS, 0.5)
            for enemy in tuple(match.enemies):
                if enemy.alive and enemy.position.distance_to(center) <= BARREL_BLAST_RADIUS + enemy.radius:
                    match.damage_enemy(enemy, blast_damage, weapon_name=weapon_name, player_index=player_index)
            for player in match.live_players:
                if player.position.distance_to(center) <= BARREL_BLAST_RADIUS + player.radius:
                    player.take_damage(min(blast_damage, player.max_health * .49))
            for other in self._terrain.obstacles:
                if other.is_barrel and Vector2(other.rect.center).distance_to(center) <= BARREL_BLAST_RADIUS + other.rect.width / 2:
                    pending.append((other, blast_damage))

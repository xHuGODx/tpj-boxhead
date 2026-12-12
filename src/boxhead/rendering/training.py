"""Target annotations for the Dev Arena."""

import pygame

from boxhead.rendering.build_panel import GOLD
from boxhead.rendering.match_view import MatchView


class TrainingView(MatchView):
    def _draw_enemy(self, surface, enemy):
        super()._draw_enemy(surface, enemy)
        if enemy.alive:
            point = self.world_to_screen(enemy.position)
            pygame.draw.circle(surface, (246, 203, 104), point, round(enemy.radius+8), 1)
            title = self._elite_font.render('TRAINING DUMMY', True, GOLD)
            surface.blit(title, title.get_rect(midbottom=(point.x, point.y-52)))

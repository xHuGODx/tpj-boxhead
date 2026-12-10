"""Draw the new arenas' pixel tiles and live map previews with Pygame."""
import random

import pygame


_PALETTES = {
    "foundry": ((63, 54, 53), (82, 70, 65), (36, 34, 39), (168, 117, 65)),
    "court": ((48, 69, 65), (66, 91, 80), (26, 42, 43), (108, 139, 105)),
}


class MapArt:
    def __init__(self, theme: str):
        self.base, self.light, self.dark, self.accent = _PALETTES[theme]
        self.floors = tuple(self._floor(theme, index) for index in range(4))
        self.wall = self._wall()

    def _floor(self, theme, index):
        tile = pygame.Surface((64, 64))
        tile.fill(self.dark)
        pygame.draw.rect(tile, self.base, (2, 2, 60, 60))
        pygame.draw.lines(tile, self.light, False, [(2, 61), (2, 2), (61, 2)], 2)
        rng = random.Random(index)
        for _ in range(16):
            x, y = rng.randrange(5, 58), rng.randrange(5, 58)
            pygame.draw.rect(tile, self.light if rng.randrange(2) else self.dark,
                             (x, y, rng.randrange(1, 4), 1))
        if theme == "foundry":
            for center in ((8, 8), (55, 8), (8, 55), (55, 55)):
                pygame.draw.circle(tile, self.dark, center, 3)
                pygame.draw.circle(tile, self.light, center, 1)
            if index == 0:
                for x in range(8, 56, 8):
                    pygame.draw.line(tile, self.dark, (x, 26), (x, 38), 3)
        else:
            pygame.draw.lines(tile, self.dark, False, [(0, 26), (17, 26), (28, 38), (28, 63)], 2)
            if index == 0:
                for x in range(36, 52, 4):
                    pygame.draw.rect(tile, self.accent, (x, 52 + x % 3, 3, 2))
        return tile

    def _wall(self):
        tile = pygame.Surface((64, 64))
        tile.fill(self.dark)
        for y in (3, 23, 43):
            pygame.draw.rect(tile, self.base, (2, y, 60, 17))
            pygame.draw.line(tile, self.accent, (2, y), (61, y))
            pygame.draw.line(tile, self.light, (2, y+1), (2, y+15))
            pygame.draw.line(tile, self.dark, (24 if y == 23 else 42, y+2),
                             (24 if y == 23 else 42, y+16), 2)
        return tile

    def floor_at(self, x, y):
        return self.floors[(x * 7 + y * 13 + (x ^ y) // 3) % len(self.floors)]

    def preview(self, definition, size):
        image = pygame.Surface(size)
        image.fill(self.dark)
        frame = image.get_rect().inflate(-12, -12)
        scale = min(frame.width / definition.bounds.width, frame.height / definition.bounds.height)
        area = pygame.Rect(0, 0, round(definition.bounds.width*scale),
                           round(definition.bounds.height*scale))
        area.center = frame.center
        for y in range(area.top, area.bottom, 12):
            for x in range(area.left, area.right, 12):
                detail = self.floor_at(x//12, y//12)
                image.blit(pygame.transform.scale(detail, (12, 12)), (x, y),
                           (0, 0, min(12, area.right-x), min(12, area.bottom-y)))
        pygame.draw.rect(image, self.accent, area, 2)
        for obstacle in definition.obstacles:
            x = area.x + round((obstacle.rect.x - definition.bounds.x) * scale)
            y = area.y + round((obstacle.rect.y - definition.bounds.y) * scale)
            side = max(3, round(obstacle.rect.width * scale))
            color = (223, 125, 75) if obstacle.is_barrel else self.accent
            pygame.draw.rect(image, color, (x, y, side, side))
        point = definition.player_start - pygame.Vector2(definition.bounds.topleft)
        pygame.draw.circle(image, (128, 222, 255), pygame.Vector2(area.topleft) + point * scale, 3)
        return image

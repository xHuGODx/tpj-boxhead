"""Mapas: dados puros (limites, obstáculos, spawns, cores). Sem desenho."""

from __future__ import annotations

from dataclasses import dataclass, replace

from pygame import Rect, Vector2

OBSTACLE_SIZE = 80  # igual ao frame_size do manifest


@dataclass(frozen=True)
class ObstacleDef:
    """Um obstáculo: hitbox + índice do frame em environment/obstacles.png."""

    rect: Rect
    sprite_index: int
    circular: bool = False

    @property
    def is_barrel(self) -> bool:
        return self.sprite_index == 2

    @property
    def key(self) -> tuple[int, int, int]:
        return self.rect.x, self.rect.y, self.sprite_index


@dataclass(frozen=True)
class DecorationDef:
    """Decoração: posição no mundo + índice em environment/decorations.png."""

    position: Vector2
    sprite_index: int


@dataclass(frozen=True)
class MapDefinition:
    name: str
    bounds: Rect
    obstacles: tuple[ObstacleDef, ...]
    decorations: tuple[DecorationDef, ...]
    spawn_points: tuple[Vector2, ...]
    floor_tiles: tuple[int, ...]
    tile_size: int
    border_color: tuple[int, int, int]
    wall_thickness: int
    player_start: Vector2
    infinite: bool = False
    description: str = "A bounded arena with obstacles and endless rounds."
    thumbnail: str | None = "maps/map_01_thumb.png"
    theme: str | None = None
    partner_start_offset: tuple[int, int] = (72, 0)

    @property
    def playable_bounds(self) -> Rect:
        """Área onde o jogador pode estar: os limites menos a espessura das paredes."""
        inset = -2 * self.wall_thickness
        return self.bounds.inflate(inset, inset)


def _obstacle(cx: int, cy: int, sprite_index: int, *, circular: bool | None = None) -> ObstacleDef:
    """Obstáculo de 80×80 centrado em (cx, cy)."""
    half = OBSTACLE_SIZE // 2
    return ObstacleDef(
        rect=Rect(cx - half, cy - half, OBSTACLE_SIZE, OBSTACLE_SIZE),
        sprite_index=sprite_index,
        circular=(sprite_index == 2 if circular is None else circular),
    )


# Índices de environment/obstacles.png (80×80, 6 frames):
#   0/1 = crates, 2 = barril, 3 = rocha, 4 = rocha grande, 5 = coluna
_OBSTACLES: tuple[ObstacleDef, ...] = (
    # centro da arena — coluna
    _obstacle(0, 0, 5),
    # noroeste — rochas e crate
    _obstacle(-600, -400, 4),
    _obstacle(-500, -400, 0),
    _obstacle(-600, -300, 3),
    # sudeste — crates
    _obstacle(400, 400, 0),
    _obstacle(500, 500, 2, circular=True),
    # norte — rochas
    _obstacle(-200, -800, 4),
    _obstacle(200, -800, 3),
    # sul — barril
    _obstacle(0, 700, 2, circular=True),
    # leste — rochas
    _obstacle(800, 0, 3),
    _obstacle(900, 100, 3),
    # oeste — barril
    _obstacle(-900, 0, 2, circular=True),
)

_DECORATIONS: tuple[DecorationDef, ...] = (
    DecorationDef(Vector2(-350, -450), 0),
    DecorationDef(Vector2(700, -200), 1),
    DecorationDef(Vector2(-800, 600), 2),
    DecorationDef(Vector2(900, 900), 3),
    DecorationDef(Vector2(-300, 1200), 4),
    DecorationDef(Vector2(400, -1100), 1),
    DecorationDef(Vector2(-1100, -900), 0),
    DecorationDef(Vector2(1300, -1200), 2),
)


ARENA: MapDefinition = MapDefinition(
    name="Arena",
    bounds=Rect(-2048, -1536, 4096, 3072),  # múltiplos de 64: paredes sem sobras
    obstacles=_OBSTACLES,
    decorations=_DECORATIONS,
    spawn_points=(
        Vector2(-1800, -1300),
        Vector2(1800, -1300),
        Vector2(-1800, 1300),
        Vector2(1800, 1300),
        Vector2(0, -1200),
        Vector2(0, 1200),
        Vector2(-1200, 0),
        Vector2(1200, 0),
    ),
    floor_tiles=(0, 1),
    tile_size=64,
    border_color=(120, 132, 150),
    wall_thickness=64,
    player_start=Vector2(0, 150),  # fora da coluna central (0, 0)
)


RUINS = replace(
    ARENA, name="Ruins", floor_tiles=(2,3),
    obstacles=tuple(_obstacle(x,y,(i%6)) for i,(x,y) in enumerate(
        [(-720,-600),(-240,-600),(240,-600),(720,-600),
         (-720,0),(-240,0),(240,0),(720,0),
         (-720,600),(-240,600),(240,600),(720,600)])),
    description="A bounded arena with columns and wide corridors.",
    thumbnail="maps/map_02_thumb.png",
)
INFINITE = replace(
    ARENA, name="Endless Lands", infinite=True, obstacles=(), decorations=(),
    spawn_points=(), wall_thickness=0, player_start=Vector2(), floor_tiles=(0,1),
    description="Explore an endless world with chunk-based terrain and endless rounds.",
    thumbnail="maps/map_03_thumb.png",
)
FOUNDRY = MapDefinition(
    name="Foundry",
    bounds=Rect(-1536, -1024, 3072, 2048),
    obstacles=tuple(_obstacle(x, y, sprite) for x, y, sprite in (
        (-352, -280, 0), (-352, -200, 1), (-352, 200, 1), (-352, 280, 0),
        (352, -280, 0), (352, -200, 1), (352, 200, 1), (352, 280, 0),
        (-512, -200, 2), (512, 200, 2), (-720, 340, 2), (720, -340, 2),
        (-960, -576, 0), (960, 576, 0), (-960, 576, 1), (960, -576, 1),
        (0, -448, 2), (0, 448, 2),
    )),
    decorations=tuple(DecorationDef(Vector2(x, y), 3) for y in (-640, -128, 128, 640)
                      for x in (-640, 0, 640)),
    spawn_points=tuple(Vector2(x, y) for x, y in (
        (-1280, -704), (0, -768), (1280, -704), (-1280, 0), (1280, 0),
        (-1280, 704), (0, 768), (1280, 704),
    )),
    floor_tiles=(0, 1), tile_size=64, border_color=(191, 131, 72),
    wall_thickness=64, player_start=Vector2(0, 128),
    description="Long loading lanes, crate barricades and explosive barrel clusters.",
    thumbnail=None, theme="foundry",
)

COURTYARD = MapDefinition(
    name="Sunken Court",
    bounds=Rect(-1728, -1152, 3456, 2304),
    obstacles=tuple(_obstacle(x, y, sprite) for x, y, sprite in (
        (-256, -192, 5), (256, -192, 5), (-256, 192, 5), (256, 192, 5),
        (-640, -424, 4), (-640, -344, 3), (640, -424, 4), (640, -344, 3),
        (-640, 424, 4), (-640, 344, 3), (640, 424, 4), (640, 344, 3),
        (-256, -640, 5), (256, -640, 5), (-256, 640, 5), (256, 640, 5),
        (-1120, -352, 3), (1120, -352, 4), (-1120, 352, 4), (1120, 352, 3),
        (-872, 0, 2), (872, 0, 2),
    )),
    decorations=tuple(DecorationDef(Vector2(x, y), sprite) for x, y, sprite in (
        (-380, 0, 1), (380, 0, 1), (0, -360, 0), (0, 360, 0),
        (-830, -560, 4), (830, 560, 4), (-936, 500, 1), (936, -500, 1),
        (-1248, 0, 0), (1248, 0, 0), (0, -840, 1), (0, 840, 1),
    )),
    spawn_points=tuple(Vector2(x, y) for x, y in (
        (-1440, -832), (0, -928), (1440, -832), (-1440, 0), (1440, 0),
        (-1440, 832), (0, 928), (1440, 832),
    )),
    floor_tiles=(2, 3), tile_size=64, border_color=(103, 158, 132),
    wall_thickness=64, player_start=Vector2(0, 0),
    description="An open central court with columns, rubble and routes on every side.",
    thumbnail=None, theme="court",
)

MAPS: dict[str, MapDefinition] = {
    "arena": ARENA, "ruins": RUINS, "foundry": FOUNDRY,
    "court": COURTYARD, "infinite": INFINITE,
}

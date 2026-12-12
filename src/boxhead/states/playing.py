"""Estado de partida: input → comandos, atualiza mundo e desenha."""

from __future__ import annotations

from collections.abc import Callable

import pygame
from pygame import Vector2

from boxhead.core.catalog import Animation, catalog
from boxhead.presentation.hud import HUD, PLAYER_COLORS
from boxhead.presentation.audio import MatchAudio
from boxhead.presentation.map_art import MapArt
from boxhead.presentation.enemy_tracker import EnemyTracker
from boxhead.presentation.sprites import SpritePainter
from boxhead.core.commands import Move
from boxhead.core.events import EventQueue
from boxhead.core.state import State, StateMachine
from boxhead.world.camera import Camera
from boxhead.world.enemy import Enemy, EnemyDef
from boxhead.world.enemy_sprite import EnemyAnimator, EnemySprite
from boxhead.world.environment_sprite import EnvironmentSprite
from boxhead.world.player_sprite import PlayerSprite
from boxhead.world.world import World

SPRITE_RENDER_SIZE = (64, 64)
SHADOW_RENDER_SIZE = (48, 14)
SHADOW_OFFSET_Y = 26
SPRITE_PER_RADIUS = 2.9 

SHOOT_ANIMATION_SECONDS = 3 / 12
CAMERA_SPEED = 8.0

CONTROL_KEYS = (pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_SPACE)


def read_controls(pressed):
    return (
        int(pygame.K_d in pressed) - int(pygame.K_a in pressed),
        int(pygame.K_s in pressed) - int(pygame.K_w in pressed),
        pygame.K_SPACE in pressed,
    )


class PlayingState(State):
    """A partida (`World`) pertence a esta instância e sobrevive a pausas.

    `enter()` corre também ao retomar da pausa, por isso não pode criar nem
    reiniciar nada que faça parte da partida; só prepara apresentação, input e
    subscrições (que `exit()` volta a retirar).
    """

    def __init__(
        self,
        machine: StateMachine,
        events: EventQueue,
        on_pause: Callable[[State], None],
        on_game_over: Callable[[World], None],
        viewport: tuple[int, int] = (1100, 700),
        world: World | None = None,
        on_augment_choice: Callable[[State], None] | None = None,
    ) -> None:
        self._machine = machine
        self._events = events
        self._on_pause = on_pause
        self._on_game_over = on_game_over
        self._on_augment_choice = on_augment_choice or (lambda state: None)

        self._world = world if world is not None else World(events=events)
        terrain = self._world.map
        self._camera = Camera(viewport, None if terrain.infinite else terrain.bounds)
        self._camera.snap(self._world.team_center)
        self._pressed: set[int] = set()
        self.player_index = 0
        self.replicated_burning: set[int] = set()
        self._shooting_timers = [0.0] * len(self._world.players)
        self._active_anims: list[Animation] = []
        self._animators: dict[int, EnemyAnimator] = {}
        self._animator_types: dict[int, str] = {}
        self._enemy_sprites: dict[str, EnemySprite] = {}
        self._show_debug = False
        self._presentation_ready = False
        self._scaled: dict[tuple[int, tuple[int, int]], pygame.Surface] = {}

    @property
    def world(self) -> World:
        return self._world

    # ------------------------------------------------------------------ ciclo de vida

    def enter(self) -> None:
        self.prepare_view()
        self._world.start_listening()
      
        held = pygame.key.get_pressed()
        self._pressed = {key for key in CONTROL_KEYS if held[key] and key != pygame.K_SPACE}

    def prepare_view(self) -> None:
        if not self._presentation_ready:
            self._load_presentation()
            self._presentation_ready = True

    def exit(self) -> None:
        self._pressed.clear()
        self._world.stop_listening()

    def _load_presentation(self) -> None:
        self._audio = MatchAudio()
        self._player_sprites = [PlayerSprite() for _ in self._world.players]
        self._env = EnvironmentSprite()
        theme = self._world.map.theme
        self._map_art = MapArt(theme) if theme else None
        self._active_anims = [
            sprite.for_state(moving=False, shooting=False, orientation=player.orientation)
            for sprite, player in zip(self._player_sprites, self._world.players, strict=True)
        ]

        self._hud = HUD()
        self._enemy_tracker = EnemyTracker()
        self._elite_font = pygame.font.Font(None, 17)
        self._painter = SpritePainter(catalog())
        self._painter.prepare([
            "weapons/pistol.png", "weapons/shotgun.png", "weapons/smg.png",
            "projectiles/player_bullet.png", "projectiles/player_pellet.png",
            "projectiles/enemy_fireball.png", "projectiles/boss_projectile.png",
            "projectiles/orbital_satellite.png", "effects/chain_explosion.png",
            "effects/explosion_large.png",
        ])

    def _enemy_sprite_for(self, definition: EnemyDef) -> EnemySprite:
        sprite = self._enemy_sprites.get(definition.name)
        if sprite is None:
            sprite = self._enemy_sprites[definition.name] = EnemySprite(definition)
        return sprite

    # ------------------------------------------------------------------ input / update

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            self._pressed.add(event.key)
            if event.key == pygame.K_ESCAPE:
                self._on_pause(self)
            elif event.key == pygame.K_F3:
                self._show_debug = not self._show_debug
        elif event.type == pygame.KEYUP:
            self._pressed.discard(event.key)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self._pressed.clear()

    def update(self, dt: float) -> None:
        animations = self.advance_world(dt, (read_controls(self._pressed),))
        self.animate_view(dt, animations)
        if not self._world.live_players:
            self._on_game_over(self._world)
        elif self._world.choice_player is not None:
            self._on_augment_choice(self)

    def advance_world(self, dt, controls):
        animations = []
        for index, (x, y, fire) in enumerate(controls):
            direction = Vector2(x, y)
            moved = self._world.apply(Move(direction), dt, index)
            fired = self._world.fire_held(dt, fire, index)
            animations.append((bool(moved and (x or y)), fired))
        self._world.update(dt)
        self._events.dispatch()
        return animations

    def animate_view(self, dt, animations):
        local = self._world.players[self.player_index]
        target = local.position if local.alive else self._world.team_center
        self._camera.follow(target, dt, CAMERA_SPEED)
        self._audio.update(self._world.sound_cues, self._world.elapsed,
                           target, local.position if local.alive and dt > 0 else None)
        for index, (moving, fired) in enumerate(animations[1:], 1):
            self._update_player_animation(index, dt, Vector2(int(moving), 0), fired)
        moving, fired = animations[0]
        self._update_animations(dt, Vector2(int(moving), 0), fired)

    def _update_player_animation(self, index, dt, direction, fired):
        if fired:
            self._shooting_timers[index] = SHOOT_ANIMATION_SECONDS
        self._shooting_timers[index] = max(0.0, self._shooting_timers[index] - dt)
        shooting = self._shooting_timers[index] > 0
        anim = self._player_sprites[index].for_state(
            moving=direction.length_squared() > 0,
            shooting=shooting,
            orientation=self._world.players[index].orientation,
        )
        if anim is not self._active_anims[index] or (fired and shooting):
            anim.reset()
            self._active_anims[index] = anim
        anim.update(dt)

    def _update_animations(self, dt: float, direction: Vector2, fired: bool) -> None:
        self._update_player_animation(0, dt, direction, fired)

        alive_ids = set()
        for enemy in (*self._world.enemies, *self._world.corpses):
            alive_ids.add(enemy.id)
            animator = self._animators.get(enemy.id)
            if animator is None or self._animator_types.get(enemy.id) != enemy.definition.name:
                animator = self._animators[enemy.id] = self._enemy_sprite_for(
                    enemy.definition
                ).animator()
                self._animator_types[enemy.id] = enemy.definition.name
            animator.update(enemy, dt)
        for enemy_id in set(self._animators) - alive_ids:
            del self._animators[enemy_id]
            self._animator_types.pop(enemy_id, None)


    def draw(self, surface: pygame.Surface) -> None:
        """Só desenha: não altera mundo nem câmara."""
        m = self._world.map
        surface.fill((12, 14, 18))

        half = self._camera.viewport / 2
        top_left = self._camera.center - half
        bottom_right = self._camera.center + half

        size = m.tile_size
        start_x = int(top_left.x // size) * size
        start_y = int(top_left.y // size) * size
        end_x = int(bottom_right.x // size + 1) * size
        end_y = int(bottom_right.y // size + 1) * size
        for x in range(start_x, end_x, size):
            for y in range(start_y, end_y, size):
                if not m.infinite and not m.bounds.collidepoint(x, y):
                    continue
                tile = (self._map_art.floor_at(x//size, y//size) if self._map_art
                        else self._env.floor_at(x//size, y//size, m.floor_tiles))
                screen = self._camera.world_to_screen(Vector2(x, y))
                surface.blit(tile, (int(screen.x), int(screen.y)))

        for deco in m.decorations:
            if not self._in_view(deco.position, top_left, bottom_right, 64):
                continue
            sprite = self._env.decoration_for(deco.sprite_index)
            screen = self._camera.world_to_screen(deco.position)
            surface.blit(sprite, sprite.get_rect(center=(int(screen.x), int(screen.y))))

        self._draw_border_walls(surface, top_left, bottom_right)

        if self._show_debug:
            for spawn in m.spawn_points:
                pygame.draw.circle(
                    surface, (90, 60, 140), self._camera.world_to_screen(spawn), 6, 1
                )

        self._draw_ammo_pickups(surface, top_left, bottom_right)
        self._burning_ids = self.replicated_burning | {
            burn.enemy.id for runner in self._world.runners
            for burn in runner.combat.burns.values() if burn.enemy.alive
        }
        self._draw_entities(surface, top_left, bottom_right)
        self._draw_bodies_and_fx(surface)
        self._draw_projectiles(surface)
        if self._show_debug:
            self._draw_hitboxes(surface)
        self._hud.draw(surface, self._world)
        self._enemy_tracker.draw(surface, self._world, self._camera, self.player_index)

    def _draw_ammo_pickups(self, surface, top_left, bottom_right) -> None:
        for pickup in self._world.ammo_drops.pickups:
            if not self._in_view(pickup.position, top_left, bottom_right, 32):
                continue
            if pickup.ttl < 5 and int(self._world.elapsed * 6) % 2:
                continue
            point = self._camera.world_to_screen(pickup.position)
            rect = pygame.Rect(0, 0, 30, 26)
            rect.center = (round(point.x), round(point.y))
            pygame.draw.circle(surface, (100, 85, 40), rect.center, 22, 2)
            pygame.draw.rect(surface, (30, 35, 24), rect, border_radius=4)
            pygame.draw.rect(surface, (225, 193, 92), rect, 2, border_radius=4)
            for dx in (-7, 0, 7):
                bullet = pygame.Rect(rect.centerx + dx - 2, rect.y + 8, 5, 12)
                pygame.draw.rect(surface, (255, 213, 100), bullet)
                pygame.draw.polygon(surface, (255, 235, 165),
                                    [(bullet.left, bullet.top), (bullet.centerx, bullet.top-4),
                                     (bullet.right-1, bullet.top)])

    def _draw_entities(self, surface: pygame.Surface, top_left: Vector2, bottom_right: Vector2):
        """Obstáculos, inimigos e jogador ordenados por profundidade (y maior = mais à frente)."""
        world = self._world
        drawables: list[tuple[float, int, Callable[[], None]]] = []
        for obstacle in world.map.obstacles:
            if self._in_view(Vector2(obstacle.rect.center), top_left, bottom_right, 80):
                drawables.append(
                    (obstacle.rect.centery, 0, lambda o=obstacle: self._blit_obstacle(surface, o))
                )
        for enemy in (*world.enemies, *world.corpses):
            if self._in_view(enemy.position, top_left, bottom_right, 64):
                drawables.append(
                    (enemy.position.y, 1, lambda e=enemy: self._draw_enemy(surface, e))
                )
        for index, player in enumerate(world.players):
            if player.alive:
                drawables.append((player.position.y, 2, lambda i=index: self._draw_player(surface, i)))
        drawables.sort(key=lambda item: (item[0], item[1]))
        for _, _, draw in drawables:
            draw()

    def _scale(self, image: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
        key = (id(image), size)
        cached = self._scaled.get(key)
        if cached is None:
            cached = pygame.transform.scale(image, size)
            self._scaled[key] = cached
        return cached

    def _blit_shadow(
        self, surface: pygame.Surface, screen_pos: Vector2, scale: float = 1.0
    ) -> None:
        size = (round(SHADOW_RENDER_SIZE[0] * scale), round(SHADOW_RENDER_SIZE[1] * scale))
        shadow = self._scale(self._player_sprites[0].shadow, size)
        offset = SHADOW_OFFSET_Y * scale
        surface.blit(shadow, shadow.get_rect(center=(screen_pos.x, screen_pos.y + offset)))

    def _draw_player(self, surface: pygame.Surface, player_index: int = 0) -> None:
        player = self._world.players[player_index]
        screen_pos = self._camera.world_to_screen(player.position)
        scale = player.size_multiplier
        if self._world.coop:
            color = PLAYER_COLORS[player_index]
            ring = pygame.Rect(0, 0, round(player.radius*2.35), round(player.radius))
            ring.center = (round(screen_pos.x), round(screen_pos.y + 20*scale))
            pygame.draw.ellipse(surface, color, ring, 2)
            tag = self._elite_font.render(f"P{player_index+1}", True, color, (18, 22, 29))
            surface.blit(tag, tag.get_rect(midbottom=(screen_pos.x, screen_pos.y-player.radius-8)))
        self._blit_shadow(surface, screen_pos, scale)
        frame = self._scale(self._active_anims[player_index].current, tuple(round(v*scale) for v in SPRITE_RENDER_SIZE))
        surface.blit(frame, frame.get_rect(center=screen_pos))
        key = ("weapons/pistol.png", "weapons/shotgun.png", "weapons/smg.png")[player.weapon_slot]
        center = screen_pos + player.orientation * player.radius
        facing_left = player.orientation.x < 0
        baseline = Vector2(-1, 0) if facing_left else Vector2(1, 0)
        self._painter.blit(surface, key, center, (round(42*scale), round(24*scale)),
                           angle=player.orientation.angle_to(baseline), flip_x=facing_left)

    def _draw_enemy(self, surface: pygame.Surface, enemy: Enemy) -> None:
        animator = self._animators.get(enemy.id)
        if animator is None: 
            return
        screen_pos = self._camera.world_to_screen(enemy.position)
        if enemy.id in self._burning_ids:
            pygame.draw.circle(surface, (255, 125, 35), screen_pos, round(enemy.radius+4), 2)
        
        scale = enemy.radius * SPRITE_PER_RADIUS / SPRITE_RENDER_SIZE[0]
        self._blit_shadow(surface, screen_pos, scale)
        side = round(SPRITE_RENDER_SIZE[0] * scale)
        if enemy.is_empowered:
            side = round(side * 1.12)  # reserve extra silhouette space for the flames
            screen_pos = screen_pos + Vector2(0,-side*.04)
        frame = self._scale(animator.current, (side, side))
        surface.blit(frame, frame.get_rect(center=screen_pos))
        if enemy.alive and (enemy.is_elite or enemy.is_prismatic):
            text = "PRISMATIC" if enemy.is_prismatic else "ELITE"
            color = (190, 120, 255) if enemy.is_prismatic else (255, 205, 75)
            label = self._elite_font.render(text, True, color)
            label_rect = label.get_rect(
                midbottom=(int(screen_pos.x), int(screen_pos.y - enemy.radius - 24))
            )
            surface.blit(label, label_rect)
        if enemy.alive and enemy.is_empowered:
            label = self._elite_font.render("RAGE",True,(255,65,55))
            offset = 40 if enemy.is_elite or enemy.is_prismatic else 24
            surface.blit(label,label.get_rect(midbottom=(int(screen_pos.x),
                                                        int(screen_pos.y-enemy.radius-offset))))
        if enemy.visual == "prepare":  
            self._draw_telegraph(surface, enemy, screen_pos)
        if enemy.alive and enemy.health < enemy.max_health and not enemy.is_boss:
            width, ratio = 40, max(0.0, enemy.health / enemy.max_health)
            bar = pygame.Rect(0, 0, width, 5)
            bar.midbottom = (int(screen_pos.x), int(screen_pos.y - enemy.radius - 16))
            pygame.draw.rect(surface, (50, 20, 20), bar)
            pygame.draw.rect(surface, (220, 70, 70), (bar.x, bar.y, int(width * ratio), bar.height))

    @staticmethod
    def _draw_telegraph(surface: pygame.Surface, enemy: Enemy, screen_pos: Vector2) -> None:
        ranged = enemy.definition.ranged
        color = ranged.color if ranged else (255, 120, 70)
        if ranged is not None and ranged.ring:
           
            radius = enemy.radius + 8 + enemy.windup_progress * 130
            pygame.draw.circle(surface, color, screen_pos, radius, 3)
            pygame.draw.circle(surface, (255, 255, 255), screen_pos, enemy.radius + 8, 1)
        else:  
            pygame.draw.line(surface, color, screen_pos, screen_pos + enemy.orientation * 70, 2)
            pygame.draw.circle(surface, color, screen_pos, enemy.radius + 6, 2)

    def _blit_obstacle(self, surface: pygame.Surface, obstacle) -> None:
      
        sprite = self._env.obstacle_for(obstacle.sprite_index)
        tl = self._camera.world_to_screen(Vector2(obstacle.rect.topleft))
        surface.blit(sprite, (int(tl.x), int(tl.y)))
        if obstacle.is_barrel:
            health = self._world.barrel_health(obstacle)
            maximum = self._world.barrel_max_health
            if 0 < health < maximum:
                bar = pygame.Rect(round(tl.x) + 20, round(tl.y) - 8, 40, 5)
                pygame.draw.rect(surface, (50, 20, 20), bar)
                pygame.draw.rect(surface, (255, 160, 50),
                                 (bar.x, bar.y, round(bar.width * health / maximum), bar.height))

    def _draw_bodies_and_fx(self, surface: pygame.Surface) -> None:
        for fx in self._world.fx:
            if fx.kind == "critical":
                pygame.draw.circle(surface, (255, 240, 120),
                                   self._camera.world_to_screen(fx.position), round(fx.radius+5), 2)
                continue
            key = ("effects/explosion_large.png" if fx.kind in ("barrel_explosion", "round_explosion")
                   else "effects/chain_explosion.png")
            frames = range(self._painter.frame_count(key))
            index = min(len(frames)-1, int(fx.progress * len(frames)))
            side = max(8, round(fx.radius * 2))
            self._painter.blit(surface, key,
                               self._camera.world_to_screen(fx.position), (side, side), index)
        for body in self._world.bodies:
            self._painter.blit(surface, "projectiles/orbital_satellite.png",
                               self._camera.world_to_screen(body.position), (32, 32),
                               int(self._world.elapsed * 10))

    def _draw_projectiles(self, surface: pygame.Surface) -> None:
        for proj in self._world.projectiles:
            if proj.critical:
                pygame.draw.circle(surface, (255, 225, 95),
                                   self._camera.world_to_screen(proj.position), max(4, round(proj.radius+2)), 1)
            side = max(14, round(proj.radius * 4))
            self._painter.blit(surface, proj.sprite_key,
                               self._camera.world_to_screen(proj.position), (side, side),
                               int(self._world.elapsed * 10),
                               proj.velocity.angle_to(Vector2(1, 0)))

    def _draw_hitboxes(self, surface: pygame.Surface) -> None:
        world, cam = self._world, self._camera
        for obstacle in world.map.obstacles:
            tl = cam.world_to_screen(Vector2(obstacle.rect.topleft))
            rect = pygame.Rect(int(tl.x), int(tl.y), obstacle.rect.width, obstacle.rect.height)
            if obstacle.circular:
                pygame.draw.circle(surface, (80, 200, 120), rect.center, rect.width // 2, 1)
            else:
                pygame.draw.rect(surface, (80, 200, 120), rect, 1)
        for player in world.live_players:
            pygame.draw.circle(surface, (80, 160, 255), cam.world_to_screen(player.position),
                               player.radius, 1)
        for enemy in world.enemies:
            pygame.draw.circle(
                surface, (255, 90, 90), cam.world_to_screen(enemy.position), enemy.radius, 1
            )

    @staticmethod
    def _in_view(point: Vector2, top_left: Vector2, bottom_right: Vector2, margin: int) -> bool:
        return (
            top_left.x - margin <= point.x <= bottom_right.x + margin
            and top_left.y - margin <= point.y <= bottom_right.y + margin
        )

    def _draw_border_walls(
        self, surface: pygame.Surface, top_left: Vector2, bottom_right: Vector2
    ) -> None:
        m = self._world.map
        if m.infinite:
            return
        tile = self._map_art.wall if self._map_art else self._env.wall_for(0)
        t = m.wall_thickness
        b = m.bounds

        def blit_at(x: int, y: int) -> None:
            if self._in_view(Vector2(x, y), top_left, bottom_right, t):
                s = self._camera.world_to_screen(Vector2(x, y))
                surface.blit(tile, (int(s.x), int(s.y)))

        for x in range(b.left, b.right, t):
            blit_at(x, b.top)
            blit_at(x, b.bottom - t)
        for y in range(b.top + t, b.bottom - t, t):
            blit_at(b.left, y)
            blit_at(b.right - t, y)

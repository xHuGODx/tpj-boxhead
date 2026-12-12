"""Mundo: arena, jogador, inimigos e projéteis; não conhece Surface.

Ordem de um tick (`update`), para a simulação ser previsível:
  1. cooldowns do jogador
  2. inimigos: FSM, movimento, separação, obstáculos
  3. projéteis: movimento varrido e acertos (publica `EnemyKilled`)
  4. remoção de mortos/expirados
  5. diretor de rondas (spawns, `RoundStarted`/`RoundEnded`)
Os eventos publicados são despachados pelo estado de partida depois do tick.
"""

from __future__ import annotations

import random
from collections import deque
from uuid import uuid4
from boxhead.game.result import RunReason, RunResult

from pygame import Rect, Vector2

from boxhead.core.commands import Command, Move, Shoot
from boxhead.core.events import (
    EnemyKilled, EventQueue, PlayerDied, RoundCompleted, RoundStarted, RunFinished, make_counter,
)
from boxhead.game.collisions.geometry import SpatialGrid, circle_circle
from boxhead.game.collisions.terrain import constrain, growth_position, obstacle_contact, obstacle_hit
from boxhead.game.augments.attributes import Modifiers
from boxhead.game.augments.catalog import Augment
from boxhead.game.augments.offers import (
    DEFAULT_OFFER,
    Offer,
    OfferConfig,
)
from boxhead.game.enemies.enemy import Enemy
from boxhead.game.enemies.definitions import EnemyDef
from boxhead.game.effects import Body, Fx
from boxhead.game.maps.definitions import ARENA, MapDefinition, ObstacleDef
from boxhead.game.player import Player
from boxhead.game.loot import AmmoDropConfig, AmmoDrops
from boxhead.game.run_player import RunPlayer
from boxhead.game.weapons.projectile import Projectile
from boxhead.game.rounds import DEFAULT_ROUNDS, RoundConfig, RoundDirector
from boxhead.game.sound import CUE_LIFETIME, SoundCue
from boxhead.game.stats import RunStats
from boxhead.game.maps.terrain import create_terrain
from boxhead.game.enemies.navigation import Navigator
from boxhead.game.enemies.states import ChaseState
from boxhead.game.maps.barrels import Barrels
from boxhead.game.weapons.firing import fire_salvo
from boxhead.game.weapons.impacts import MAX_ENEMY_RADIUS_HINT, advance_projectile, detonate_round, emit_projectile

SPAWN_JITTER = 10


class Match:
    def __init__(
        self,
        map: MapDefinition = ARENA,
        player: Player | None = None,
        events: EventQueue | None = None,
        rng: random.Random | None = None,
        rounds: RoundConfig | None = DEFAULT_ROUNDS,
        base_modifiers: Modifiers | None = None,
        viewport: tuple[int, int] = (1100, 700),
        ammo_drops: AmmoDropConfig = AmmoDropConfig(),
        partner: Player | None = None,
        partner_modifiers: Modifiers | None = None,
    ) -> None:
        self.viewport = viewport
        self.rng = rng if rng is not None else random.Random()
        self.map = create_terrain(map, self.rng.getrandbits(64))
        self.navigator = Navigator(self.map)
        self.barrels = Barrels(self.map)
        primary = player if player is not None else Player(position=Vector2(map.player_start))
        self.players = (primary,) if partner is None else (primary, partner)
        bases = (base_modifiers, partner_modifiers)
        self.runners = tuple(RunPlayer(p, bases[i], i) for i, p in enumerate(self.players))
        if partner is not None:
            constrain(self.map, partner.position, partner.radius)
        self.events = events if events is not None else EventQueue()
        self.stats = RunStats()
        self.run_id = uuid4().hex
        self.elapsed = 0.0
        self.result: RunResult | None = None
        self._death_published = False
        self._listening = False
        self.last_kill_weapon: str | None = None
        self.ammo_notice_left = 0.0
        self.ammo_drops = AmmoDrops(ammo_drops)
        # `base_modifiers`: a base da partida (melhorias permanentes do perfil). Os augments
        # somam-se a ela e tudo é recalculado do zero, nunca por cima de valores já alterados.
        self.bodies: list[Body] = []  # corpos a desenhar (satélites, ...)
        self.fx: list[Fx] = []  # efeitos visuais de curta duração
        self.sound_cues: deque[SoundCue] = deque(maxlen=64)
        self._next_sound_id = make_counter()
        self.enemies: list[Enemy] = []
        self.corpses: list[Enemy] = []
        self.projectiles: list[Projectile] = []
        self.director = RoundDirector(rounds) if rounds is not None else None
        self._next_enemy_id = make_counter()
        self._grid: SpatialGrid[Enemy] = SpatialGrid(128)

    @property
    def player(self) -> Player:
        return self.players[0]

    @property
    def inventory(self):
        return self.runners[0].inventory

    @property
    def progression(self):
        return self.runners[0].progression

    @property
    def combat(self):
        return self.runners[0].combat

    @property
    def behaviors(self):
        return self.runners[0].behaviors

    @property
    def coop(self) -> bool:
        return len(self.players) == 2

    @property
    def live_players(self) -> tuple[Player, ...]:
        return tuple(player for player in self.players if player.alive)

    @property
    def team_center(self) -> Vector2:
        live = self.live_players
        return sum((p.position for p in live), Vector2()) / len(live) if live else self.player.position

    @property
    def choice_player(self) -> int | None:
        return next((i for i, runner in enumerate(self.runners) if runner.progression.pending_choices), None)

    @property
    def bounds(self) -> Rect:
        return self.map.bounds

    @property
    def burning_enemy_ids(self) -> set[int]:
        return {burn.enemy.id for runner in self.runners
                for burn in runner.combat.burns.values() if burn.enemy.alive}

    @property
    def alive_enemy_count(self) -> int:
        return sum(1 for e in self.enemies if e.alive)

    def start_listening(self) -> None:
        if self._listening:
            return
        self.stats.attach(self.events)
        for runner in self.runners:
            runner.progression.attach(self.events)
        self.events.subscribe(RoundStarted, self._on_round_started)
        self.events.subscribe(RoundCompleted, self._on_round_completed)
        self._listening = True

    def stop_listening(self) -> None:
        if not self._listening:
            return
        self.stats.detach()
        for runner in self.runners:
            runner.progression.detach()
        self.events.unsubscribe(RoundStarted, self._on_round_started)
        self.events.unsubscribe(RoundCompleted, self._on_round_completed)
        self._listening = False

    def _on_round_started(self, event: RoundStarted) -> None:
        self.last_kill_weapon = None
        live = self.live_players
        if not self.coop or len(live) != 1:
            return
        survivor = live[0]
        fallen = next(p for p in self.players if not p.alive)
        candidates = [survivor.position + Vector2(radius, 0).rotate(angle)
                      for radius in (72, 108, 144, 196, 260)
                      for angle in range(0, 360, 45)]
        for position in candidates:
            if self.can_spawn_at(position, fallen.radius):
                fallen.position = position
                fallen.health = fallen.max_health * .5
                return
        # The survivor is already in playable space. Try a reachable growth path
        # if the fallen player has a larger body than the survivor.
        position = growth_position(self.map, survivor.position, survivor.radius, fallen.radius)
        if position is not None:
            fallen.position = position
            fallen.health = fallen.max_health * .5

    def _on_round_completed(self, event: RoundCompleted) -> None:
        for runner in self.runners:
            player = runner.player
            weapon = player.weapon.name if self.coop else (event.weapon_name or player.weapon.name)
            if player.arsenal.is_unlocked(weapon):
                runner.progression.reward_round(event.round_number, weapon)

    # ------------------------------------------------------------------ augments

    def draw_offer(self, config: OfferConfig = DEFAULT_OFFER, *, player_index: int = 0) -> Offer:
        return self.runners[player_index].draw_offer(
            self.rng, lambda: self.growth_position(player_index), config,
        )

    def clear_offer(self, player_index: int = 0) -> None:
        self.runners[player_index].offer = None

    def choose_augment(self, augment: Augment, player_index: int = 0) -> None:
        self.runners[player_index].choose_augment(augment, lambda: self.growth_position(player_index))

    # ------------------------------------------------------------------ comandos

    def step(self, dt: float, controls: tuple[tuple[int, int, bool], ...]) -> list[tuple[bool, bool]]:
        """Advance one tick, returning movement and firing flags for each player."""
        animations = []
        for index, (x, y, fire) in enumerate(controls):
            moved = self.apply(Move(Vector2(x, y)), dt, index)
            fired = self.fire_held(dt, fire, index)
            animations.append((bool(moved and (x or y)), fired))
        self.update(dt)
        self.events.dispatch()
        return animations

    def apply(self, command: Command, dt: float, player_index: int = 0) -> bool:
        player = self.players[player_index]
        if self.result is not None or not player.alive:
            return False
        if isinstance(command, Shoot):
            weapon = player.try_fire()
            if weapon is None:
                return False
            fire_salvo(self, weapon, player_index=player_index)
            return True
        player.apply(command, dt)
        constrain(self.map, player.position, player.radius)
        return True

    def fire_held(self, dt: float, held: bool, player_index: int = 0) -> bool:
        """Consume only elapsed firing time; idle/empty frames never bank shots."""
        player = self.players[player_index]
        active = held and player.alive and self.result is None
        fired = False
        for weapon, remaining in player.arsenal.held_shots(dt, active, player.try_fire):
            fire_salvo(self, weapon, self.elapsed + dt - remaining, remaining, player_index)
            fired = True
        return fired

    def emit_projectile(self, projectile: Projectile) -> None:
        emit_projectile(self, projectile)

    def growth_position(self, player_index=0):
        player = self.players[player_index]
        new = 24 * (1 + .05 * (player.modifiers.siege_stacks + 1))
        return growth_position(self.map, player.position, player.radius, new)

    # ------------------------------------------------------------------ inimigos

    def spawn_enemy(
        self,
        definition: EnemyDef,
        position: Vector2,
        *,
        health_multiplier: float = 1.0,
        speed_multiplier: float = 1.0,
        jitter: float = SPAWN_JITTER,
        damage_multiplier: float = 1.0,
        reward_multiplier: float = 1.0,
        xp_reward_multiplier: float = 1.0,
        timing_multiplier: float = 1.0,
        damage_cap_fraction: float | None = None,
        is_elite: bool = False,
        is_prismatic: bool = False,
        lethal_attacks: bool = False,
    ) -> Enemy:
        offset = Vector2(
            self.rng.uniform(-jitter, jitter),
            self.rng.uniform(-jitter, jitter),
        )
        enemy = Enemy(
            id=self._next_enemy_id(),
            definition=definition,
            damage_multiplier=damage_multiplier,
            reward_multiplier=reward_multiplier,
            xp_reward_multiplier=xp_reward_multiplier,
            timing_multiplier=timing_multiplier,
            damage_cap_fraction=damage_cap_fraction,
            is_elite=is_elite,
            is_prismatic=is_prismatic,
            lethal_attacks=lethal_attacks,
            position=Vector2(position) + offset,
            health=definition.max_health * health_multiplier,
            speed=definition.speed * speed_multiplier,
            steer_degrees=self.rng.choice((-1, 1)) * self.rng.uniform(8, 20),
        )
        self.enemies.append(enemy)
        return enemy

    def can_spawn_at(self, position: Vector2, radius: float) -> bool:
        area = self.map.playable_bounds
        if not (area.left + radius <= position.x <= area.right - radius
                and area.top + radius <= position.y <= area.bottom - radius):
            return False
        if any(obstacle_contact(position, radius, o) is not None for o in self.map.obstacles):
            return False
        return not any(e.alive and circle_circle(position, radius, e.position, e.radius)
                       for e in self.enemies)

    # ------------------------------------------------------------------ serviços de comportamentos

    def damage_enemy(self, enemy: Enemy, amount: float, chain_depth: int = 0, *,
                     weapon_name: str | None = None, player_index: int = 0) -> bool:
        """Único caminho de dano a inimigos: a morte publica o evento e chama os ganchos.

        `chain_depth` conta mortes encadeadas por efeitos (explosões), para as limitar.
        """
        if not enemy.take_damage(amount):
            return False
        runner = self.runners[player_index]
        weapon_name = weapon_name or runner.player.weapon.name
        self.last_kill_weapon = weapon_name
        d = enemy.definition
        if enemy.is_boss:
            for projectile in self.projectiles:
                if projectile.hostile and projectile.owner_id == enemy.id:
                    projectile.alive = False
        self.corpses.append(enemy)
        self.events.publish(EnemyKilled(enemy.id, round(d.xp_reward*enemy.reward_multiplier
                                                        * enemy.xp_reward_multiplier),
                                        round(d.coin_reward*enemy.reward_multiplier), d.is_boss,
                                        weapon_name, enemy.is_prismatic))
        self.ammo_drops.drop(enemy.position, self.rng)
        for behavior in tuple(runner.behaviors.values()):
            behavior.on_kill(self, enemy, chain_depth, weapon_name)
        return True

    def enemy_candidates(self, area: Rect) -> list[Enemy]:
        """Broad-phase candidates. Callers apply the query-specific contact test."""
        return self._grid.query(area)

    def enemies_near(self, position: Vector2, radius: float) -> list[Enemy]:
        """Inimigos vivos cujo círculo toca o círculo (position, radius)."""
        reach = int(radius) + MAX_ENEMY_RADIUS_HINT
        probe = Rect(int(position.x) - reach, int(position.y) - reach, 2 * reach, 2 * reach)
        return [
            e
            for e in self._grid.query(probe)
            if e.alive and e.position.distance_to(position) <= radius + e.radius
        ]

    def line_of_sight(self, start: Vector2, end: Vector2) -> bool:
        """True se nenhum obstáculo está entre os dois pontos."""
        return all(
            obstacle_hit(start, end, obstacle) is None
            for obstacle in self.map.obstacles
        )

    def add_fx(self, kind: str, position: Vector2, radius: float, duration: float) -> None:
        self.fx.append(Fx(kind, Vector2(position), radius, duration, duration))
        if kind in ("explosion", "round_explosion", "barrel_explosion"):
            self._emit_sound("explosion", position)

    def _emit_sound(self, kind: str, position: Vector2) -> None:
        self.sound_cues.append(SoundCue(self._next_sound_id(), kind, Vector2(position), self.elapsed))

    def rebuild_spatial_index(self) -> None:
        self._rebuild_grid()

    def _rebuild_grid(self) -> None:
        self._grid.clear()
        for enemy in self.enemies:
            if enemy.alive:
                r = int(enemy.radius)
                x, y = int(enemy.position.x), int(enemy.position.y)
                self._grid.insert(enemy, Rect(x - r, y - r, 2 * r, 2 * r))

    def _update_enemy(self, enemy: Enemy, dt: float) -> None:
        live = self.live_players
        if not enemy.alive or not live:
            return
        target = min(live, key=lambda player: enemy.position.distance_squared_to(player.position))
        enemy.steering = self.navigator.direction(enemy.id, enemy.position, target.position, enemy.radius)
        enemy.can_see = self.line_of_sight(enemy.position, target.position)
        was_swinging = enemy.state_name == "attack"
        enemy.update(dt, target)
        if enemy.outbox:  # disparos novos (inimigos à distância)
            self._emit_sound("boss_burst" if enemy.is_boss else "red_fireball", enemy.position)
            self.projectiles.extend(enemy.outbox)
            enemy.outbox.clear()
        elif was_swinging and enemy.state_name == "recovery":
            self._emit_sound("zombie_swing", enemy.position)
        # Separação: cada um recua metade da sobreposição; o par resolve-se em conjunto.
        r = int(enemy.radius) + 4
        x, y = int(enemy.position.x), int(enemy.position.y)
        for other in self._grid.query(Rect(x - r, y - r, 2 * r, 2 * r)):
            if other is enemy or not other.alive:
                continue
            contact = circle_circle(enemy.position, enemy.radius, other.position, other.radius)
            if contact:
                enemy.position += contact.push_out * 0.5
        for player in self.live_players:
            contact = circle_circle(enemy.position, enemy.radius, player.position, player.radius)
            if contact:
                enemy.position += contact.push_out
        constrain(self.map, enemy.position, enemy.radius)

    # ------------------------------------------------------------------ projéteis

    def detonate_round(self, projectile: Projectile, point: Vector2) -> None:
        detonate_round(self, projectile, point)

    @property
    def barrel_max_health(self) -> float:
        return self.barrels.max_health(self.director, self.coop)

    def barrel_health(self, obstacle: ObstacleDef) -> float:
        return self.barrels.health(obstacle, self.barrel_max_health)

    def damage_barrel(self, obstacle: ObstacleDef, amount: float, *,
                      weapon_name: str | None = None, player_index: int = 0) -> None:
        self.barrels.damage(self, obstacle, amount, weapon_name=weapon_name, player_index=player_index)

    # ------------------------------------------------------------------ tick

    def update(self, dt: float) -> None:
        if self.result is not None:
            return
        self._refresh_terrain()
        self.navigator.begin_frame()
        self.elapsed += dt
        while self.sound_cues and self.elapsed - self.sound_cues[0].at > CUE_LIFETIME:
            self.sound_cues.popleft()
        for runner in self.runners:
            runner.combat.refresh(self)
            runner.player.update(dt)
        self.ammo_notice_left = max(0.0, self.ammo_notice_left - dt)

        self._rebuild_grid()
        for enemy in self.enemies:
            self._update_enemy(enemy, dt)

        self._rebuild_grid()
        for proj in self.projectiles:
            if proj.alive:
                advance_projectile(self, proj, dt)

        for runner in self.runners:
            if runner.player.alive:
                for behavior in tuple(runner.behaviors.values()):
                    behavior.update(self, dt)
            runner.combat.update(self)
        for runner in self.runners:
            player = runner.player
            if not player.alive:
                runner.combat.echoes.clear()
                if player.revivals_left:
                    player.revivals_used += 1
                    player.health = player.max_health * .5
        for effect in self.fx:
            effect.ttl -= dt
        self.fx = [f for f in self.fx if f.ttl > 0]
        self.bodies = [body for runner in self.runners if runner.player.alive
                       for behavior in runner.behaviors.values() for body in behavior.bodies(self)]

        self.enemies = [e for e in self.enemies if e.alive]
        for corpse in self.corpses:
            corpse.death_age += dt
        self.corpses = [e for e in self.corpses if e.death_age < 1.0]
        self.navigator.retain({e.id for e in self.enemies})
        self.projectiles = [p for p in self.projectiles if p.alive]
        if self.ammo_drops.update_team(dt, self.players):
            self.ammo_notice_left = 1.5

        if self.director is not None and self.live_players:
            self.director.update(dt, self)
        if not self.live_players and not self._death_published:
            self._death_published = True
            self.events.publish(PlayerDied(self.run_id))

    def _refresh_terrain(self) -> None:
        center = self.team_center
        terrain_changed = self.map.update(center, tuple(player.position for player in self.live_players))
        if not self.map.infinite:
            return
        if terrain_changed:
            self.navigator.clear()
        live = self.live_players
        for enemy in self.enemies:
            if enemy.alive and live and all(
                enemy.position.distance_squared_to(p.position) > 1450**2 for p in live
            ):
                candidates = self.map.spawn_candidates(min(live, key=lambda p: p.position.distance_squared_to(enemy.position)).position,
                                                       900, self.viewport, 100+enemy.radius)
                point = next((p for p in candidates if self.can_spawn_at(p, enemy.radius)), None)
                if point is not None:
                    enemy.position = Vector2(point)
                    enemy.outbox.clear()
                    enemy.change_state(ChaseState())
        loaded = self.map.contains_loaded
        self.projectiles = [p for p in self.projectiles if loaded(p.position)]
        self.corpses = [e for e in self.corpses if loaded(e.position)]
        self.fx = [f for f in self.fx if loaded(f.position)]
        self.ammo_drops.pickups = [p for p in self.ammo_drops.pickups if loaded(p.position)]

    # ------------------------------------------------------------------ colisões com o mapa

    def finish(self, reason: RunReason) -> RunResult:
        """Congela um único resultado; chamadas repetidas devolvem o mesmo objeto."""
        if self.result is None:
            self.result = RunResult(self.run_id, reason, self.stats.round,
                                    self.stats.kills, self.progression.level,
                                    self.progression.total_xp, self.stats.coins, self.elapsed, self.map.name)
            self.events.publish(RunFinished(self.result))
        return self.result

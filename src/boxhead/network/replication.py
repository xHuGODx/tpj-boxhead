"""Full render snapshots. Only the host advances combat or chooses rewards."""
from collections import deque
from dataclasses import asdict
from types import SimpleNamespace

from pygame import Rect, Vector2

from boxhead.game.augments.attributes import Modifiers, WeaponModifiers
from boxhead.game.augments.catalog import AUGMENTS_BY_ID
from boxhead.game.enemies.definitions import BASIC, BOSS, RAGE_BASIC, RED
from boxhead.game.effects import Body, Fx
from boxhead.game.loot import AmmoPickup
from boxhead.game.maps.definitions import DecorationDef, ObstacleDef
from boxhead.game.progression import AugmentChoice
from boxhead.game.weapons.projectile import Projectile
from boxhead.game.rounds import Phase
from boxhead.game.sound import SoundCue

ENEMIES = {definition.name: definition for definition in (BASIC, BOSS, RAGE_BASIC, RED)}
SHOT_SPRITES = (
    "projectiles/player_bullet.png", "projectiles/player_pellet.png",
    "projectiles/enemy_fireball.png", "projectiles/boss_projectile.png",
)


def snapshot(world, animations, offer, paused):
    director = world.director
    players = []
    for runner, animation in zip(world.runners, animations, strict=True):
        p, prog = runner.player, runner.progression
        players.append({
            "position": list(p.position),
            "facing": list(p.orientation),
            "hp": p.health,
            "ammo": p.ammo,
            "modifiers": asdict(p.modifiers),
            "temporary": [p.temporary_move, p.temporary_as, p.revivals_used],
            "progress": [prog.level, prog.xp, prog.total_xp],
            "choices": [asdict(choice) for choice in prog._choices],
            "build": [[a.id, n] for a, n in runner.inventory.owned()],
            "animation": animation,
        })
    return {
        "elapsed": world.elapsed,
        "round": [director.round_number, director.phase.value, director.intermission_left,
                  director.pending, director.is_boss_round],
        "team": [world.stats.kills, world.stats.coins, world.ammo_notice_left],
        "players": players,
        "enemies": [
            [e.id, e.definition.name, *e.position, *e.orientation, e.health, e.max_health,
             e.alive, e.visual, e.windup_progress, e.is_elite, e.is_prismatic, e.is_empowered]
            for e in (*world.enemies, *world.corpses)
        ],
        "shots": [
            [*p.position, *p.velocity, p.radius, SHOT_SPRITES.index(p.sprite_key), p.critical]
            for p in world.projectiles if p.alive
        ],
        "pickups": [[*p.position, p.ttl] for p in world.ammo_drops.pickups],
        "bodies": [[*b.position, b.radius, b.color] for b in world.bodies],
        "fx": [[f.kind, *f.position, f.radius, f.ttl, f.duration] for f in world.fx],
        "sounds": [[c.sequence, c.kind, *c.position, c.at] for c in world.sound_cues],
        "burning": sorted({b.enemy.id for r in world.runners for b in r.combat.burns.values()}),
        "bounds": list(world.map.bounds),
        "walls": [[*o.rect, o.sprite_index, o.circular] for o in world.map.obstacles],
        "deco": [[*d.position, d.sprite_index] for d in world.map.decorations],
        "barrels": [[*key, amount] for key, amount in world.barrels.damage_entries()],
        "offer": offer,
        "paused": sorted(paused),
    }


def apply_snapshot(world, data):
    """Update a render-only Match using catalog keys and primitive fields."""
    world.elapsed = data["elapsed"]
    director = world.director
    n, phase, seconds, pending, boss = data["round"]
    director.round_number, director.phase = n, Phase(phase)
    director.intermission_left, director.pending, director.is_boss_round = seconds, pending, boss
    world.stats.round = n
    world.stats.kills, world.stats.coins, world.ammo_notice_left = data["team"]
    for runner, state in zip(world.runners, data["players"], strict=True):
        p, prog = runner.player, runner.progression
        values = dict(state["modifiers"])
        values["weapons"] = {name: WeaponModifiers(**mods) for name, mods in values["weapons"].items()}
        p.modifiers = Modifiers(**values)
        p.position, p.orientation = Vector2(state["position"]), Vector2(state["facing"])
        p.health = state["hp"]
        p.arsenal._ammo[p.weapon.name] = state["ammo"]
        p.temporary_move, p.temporary_as, p.revivals_used = state["temporary"]
        prog.level, prog.xp, prog.total_xp = state["progress"]
        prog._choices = deque(AugmentChoice(**choice) for choice in state["choices"])
        runner.inventory._owned = {key: (AUGMENTS_BY_ID[key], count) for key, count in state["build"]}
    world.enemies, world.corpses = [], []
    for row in data["enemies"]:
        eid, name, x, y, dx, dy, hp, maximum, alive, visual, windup, elite, prismatic, empowered = row
        definition = ENEMIES[name]
        enemy = SimpleNamespace(
            id=eid, definition=definition, position=Vector2(x, y), orientation=Vector2(dx, dy),
            health=hp, max_health=maximum, alive=alive, visual=visual, windup_progress=windup,
            is_elite=elite, is_prismatic=prismatic, is_empowered=empowered,
            radius=definition.radius, is_boss=definition.is_boss,
        )
        (world.enemies if alive else world.corpses).append(enemy)
    world.projectiles = [Projectile(Vector2(x, y), Vector2(dx, dy), 0, radius, 0,
                                    sprite_key=SHOT_SPRITES[sprite], critical=critical)
                         for x, y, dx, dy, radius, sprite, critical in data["shots"]]
    world.ammo_drops.pickups = [AmmoPickup(Vector2(x, y), ttl) for x, y, ttl in data["pickups"]]
    world.bodies = [Body(Vector2(x, y), radius, color) for x, y, radius, color in data["bodies"]]
    world.fx = [Fx(kind, Vector2(x, y), radius, ttl, duration)
                for kind, x, y, radius, ttl, duration in data["fx"]]
    world.sound_cues.clear()
    world.sound_cues.extend(SoundCue(seq, kind, Vector2(x, y), at)
                            for seq, kind, x, y, at in data.get("sounds", ()))
    world.map.obstacles = tuple(ObstacleDef(Rect(x, y, w, h), sprite, circular)
                                for x, y, w, h, sprite, circular in data["walls"])
    world.map.decorations = tuple(DecorationDef(Vector2(x, y), i) for x, y, i in data["deco"])
    if world.map.infinite:
        world.map.bounds = Rect(data["bounds"])
        world.map.playable_bounds = world.map.bounds
    world.barrels._damage = {(x, y, i): damage for x, y, i, damage in data["barrels"]}
    return [state["animation"] for state in data["players"]]


class SnapshotMotion:
    """Smooth remote positions between snapshots without predicting gameplay."""
    def __init__(self):
        self._tracks = []
        self._blend = 1.0

    def apply(self, world, data):
        previous_players = [(Vector2(p.position), p.alive) for p in world.players]
        previous_enemies = {e.id: (Vector2(e.position), e.alive) for e in (*world.enemies, *world.corpses)}
        animations = apply_snapshot(world, data)
        self._tracks.clear()
        if data["offer"] is None and not data["paused"]:
            for player, old in zip(world.players, previous_players, strict=True):
                self._track(player, old)
            for enemy in (*world.enemies, *world.corpses):
                if enemy.id in previous_enemies:
                    self._track(enemy, previous_enemies[enemy.id])
        self._blend = 0.0
        return animations

    def _track(self, actor, old):
        previous, alive = old
        destination = Vector2(actor.position)
        if alive == actor.alive and 0 < previous.distance_squared_to(destination) < 120**2:
            actor.position = Vector2(previous)
            self._tracks.append((actor, previous, destination))

    def advance(self, dt):
        self._blend = min(1.0, self._blend + dt / .05)
        for actor, start, end in self._tracks:
            actor.position = start.lerp(end, self._blend)

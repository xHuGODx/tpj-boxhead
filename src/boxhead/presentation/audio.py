"""Play short combat effects with distance falloff and local footsteps."""

import logging

import pygame

from boxhead.core.assets import ASSETS_ROOT
from boxhead.world.sound import CUE_LIFETIME

logger = logging.getLogger(__name__)

# Base gain, audible range and minimum spacing between sounds of the same kind.
COMBAT_SOUNDS = {
    "explosion": (.57, 900, .10),
    "boss_burst": (.56, 900, .14),
    "red_fireball": (.38, 700, .07),
    "zombie_swing": (.23, 380, .09),
    "shot_pistol": (.35, 750, .035),
    "shot_shotgun": (.44, 900, .035),
    "shot_smg": (.28, 700, .035),
}
STEP_STRIDE = 63.0
MAX_STEP_DELTA = 120.0


class MatchAudio:
    def __init__(self) -> None:
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        self._last_sequence = 0
        self._last_played: dict[str, float] = {}
        self._position: pygame.Vector2 | None = None
        self._stride = 0.0
        self._step = 0
        if pygame.mixer.get_init() is None:
            return
        for kind in (*COMBAT_SOUNDS, "step_1", "step_2"):
            try:
                self._sounds[kind] = pygame.mixer.Sound(ASSETS_ROOT / "audio" / f"{kind}.wav")
            except (OSError, pygame.error) as error:
                logger.warning("Could not load sound %s: %s", kind, error)

    def update(self, cues, elapsed: float, listener: pygame.Vector2,
               walking_position: pygame.Vector2 | None) -> None:
        if not self._sounds:
            return
        for cue in cues:
            if cue.sequence <= self._last_sequence:
                continue
            self._last_sequence = cue.sequence
            settings = COMBAT_SOUNDS.get(cue.kind)
            if settings is None or elapsed - cue.at > CUE_LIFETIME:
                continue
            gain, reach, interval = settings
            if elapsed - self._last_played.get(cue.kind, float("-inf")) < interval:
                continue
            offset = cue.position - listener
            proximity = max(0.0, 1.0 - offset.length() / reach)
            if proximity and self._play(cue.kind, gain * proximity, offset.x / 550):
                self._last_played[cue.kind] = elapsed
        self._walk(walking_position)

    def _walk(self, position: pygame.Vector2 | None) -> None:
        previous = self._position
        self._position = None if position is None else pygame.Vector2(position)
        if previous is None or position is None:
            self._stride = 0.0
            return
        distance = previous.distance_to(position)
        if distance > MAX_STEP_DELTA:  # Teleports and large network corrections.
            self._stride = 0.0
            return
        self._stride += distance
        if self._stride >= STEP_STRIDE:
            self._stride %= STEP_STRIDE
            self._step = 1 - self._step
            self._play(f"step_{self._step + 1}", .20)

    def _play(self, kind: str, gain: float, pan: float = 0.0) -> bool:
        sound = self._sounds.get(kind)
        if sound is None:
            return False
        channel = pygame.mixer.find_channel()
        if channel is None:
            return False
        pan = max(-1.0, min(1.0, pan))
        channel.play(sound)
        channel.set_volume(gain * (1 - .7 * max(0.0, pan)),
                           gain * (1 - .7 * max(0.0, -pan)))
        return True

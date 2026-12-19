"""Play the background track and positional combat effects."""

import logging

import pygame

from boxhead.config import ASSETS_ROOT
from boxhead.game.sound import CUE_LIFETIME

logger = logging.getLogger(__name__)
MUSIC_VOLUME = .18
SFX_VOLUME = 1.0

def set_audio_volumes(music: float, sfx: float) -> None:
    global MUSIC_VOLUME, SFX_VOLUME
    MUSIC_VOLUME = max(0.0, min(1.0, float(music)))
    SFX_VOLUME = max(0.0, min(1.0, float(sfx)))
    if pygame.mixer.get_init() is not None:
        pygame.mixer.music.set_volume(MUSIC_VOLUME)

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


def start_background_music() -> None:
    if pygame.mixer.get_init() is None:
        return
    try:
        pygame.mixer.music.load(ASSETS_ROOT / "audio" / "zombie-main-music.ogg")
        pygame.mixer.music.set_volume(MUSIC_VOLUME)
        pygame.mixer.music.play(loops=-1)
    except (OSError, pygame.error) as error:
        logger.warning("Could not start background music: %s", error)


class MatchAudio:
    def __init__(self) -> None:
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        self._last_sequence = 0
        self._last_played: dict[str, float] = {}
        if pygame.mixer.get_init() is None:
            return
        for kind in COMBAT_SOUNDS:
            try:
                self._sounds[kind] = pygame.mixer.Sound(ASSETS_ROOT / "audio" / f"{kind}.wav")
            except (OSError, pygame.error) as error:
                logger.warning("Could not load sound %s: %s", kind, error)

    def update(self, cues, elapsed: float, listener: pygame.Vector2) -> None:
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

    def _play(self, kind: str, gain: float, pan: float = 0.0) -> bool:
        sound = self._sounds.get(kind)
        if sound is None:
            return False
        channel = pygame.mixer.find_channel()
        if channel is None:
            return False
        pan = max(-1.0, min(1.0, pan))
        channel.play(sound)
        channel.set_volume(gain * SFX_VOLUME * (1 - .7 * max(0.0, pan)),
                           gain * SFX_VOLUME * (1 - .7 * max(0.0, -pan)))
        return True

"""Composição da aplicação e Game Loop; sem regras de gameplay."""

import logging
import random
from copy import deepcopy

import pygame

from boxhead.config import AppConfig
from boxhead.rendering.catalog import catalog
from boxhead.core.events import EventQueue
from boxhead.core.state import State, StateMachine
from boxhead.audio import start_background_music, set_audio_volumes
from boxhead.rendering.display import Display
from boxhead.profile import LoadStatus, Profile, ProfileStore, default_profile_path
from boxhead.shop import profile_modifiers, purchase, owned_weapons, refund_legacy_weapon_upgrades
from boxhead.screens.augment_select import AugmentSelectState
from boxhead.screens.game_over import GameOverState
from boxhead.screens.menu import MenuState
from boxhead.screens.settings import SettingsState
from boxhead.screens.network_coop import NetworkCoopState
from boxhead.screens.coop_menu import CoopMenuState
from boxhead.screens.map_select import MapSelectState
from boxhead.game.maps.definitions import MAPS
from boxhead.screens.paused import PausedState
from boxhead.screens.playing import PlayingState
from boxhead.screens.shop import ShopState
from boxhead.screens.encyclopedia import EncyclopediaState
from boxhead.screens.dev_arena import DevArenaState
from boxhead.game.result import RunReason, RunResult
from boxhead.game.match import Match
from boxhead.game.player import Player
from boxhead.game.weapons.definitions import WEAPONS

logger = logging.getLogger(__name__)


_WARN_STATUSES = (LoadStatus.RECOVERED, LoadStatus.INCOMPATIBLE)


class App:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig()
        self._running = False
        self._events = EventQueue()
        self._machine: StateMachine | None = None
        # Perfil local (#17): saldo e melhorias permanentes, partilhados por todas as partidas.
        self.profile_store = ProfileStore(self.config.profile_path or default_profile_path())
        loaded = self.profile_store.load()
        self.profile: Profile = loaded.profile
        candidate = deepcopy(self.profile)
        if refund_legacy_weapon_upgrades(candidate):
            try:
                self.profile_store.commit(self.profile, candidate)
            except OSError as error:
                logger.warning("Could not refund retired upgrades: %s", error)
        fullscreen = (self.config.fullscreen if self.config.fullscreen is not None
                      else self.profile.preferences.get("fullscreen") is True)
        self._display = Display(self.config.window_size, fullscreen)
        set_audio_volumes(self.profile.preferences.get("music_volume", .18),
                          self.profile.preferences.get("sfx_volume", 1.0))
        self._profile_notice = loaded.detail if loaded.status in _WARN_STATUSES else None
        self._selected_map = "arena"
        self._selected_weapon = "Pistol"
        self._pending_results: dict[str, RunResult] = {}
        self._active_world: Match | None = None  # partida em curso, ainda por creditar

    def stop(self) -> None:
        self._running = False

    def _toggle_fullscreen(self) -> None:
        if self._display.screen is None:
            return
        try:
            self._display.toggle()
        except pygame.error as error:
            logger.warning("Could not change display mode: %s", error)
            return
        candidate = deepcopy(self.profile)
        candidate.preferences["fullscreen"] = self._display.fullscreen
        try:
            self.profile_store.commit(self.profile, candidate)
        except OSError as error:
            logger.warning("Display mode changed, but preference could not be saved: %s", error)

    # ------------------------------------------------------------------ perfil

    def _retry_rewards(self) -> None:
        for run_id, result in list(self._pending_results.items()):
            try:
                self.profile_store.credit_run(self.profile, run_id, result.coins)
            except OSError as error:
                logger.warning("Reward %s pending: %s", run_id, error)
                self._profile_notice = "Reward not saved yet; retrying in the menu."
                return
            del self._pending_results[run_id]
        self._profile_notice = None

    def _finish_run(self, world: Match | None = None, reason: RunReason = "quit") -> RunResult | None:
        world = world if world is not None else self._active_world
        if world is None:
            return None
        # Recompensas já publicadas são contabilizadas antes do snapshot.
        self._events.dispatch()
        result = world.finish(reason)
        world.stop_listening()
        self._pending_results[result.run_id] = result
        self._retry_rewards()
        if world is self._active_world:
            self._active_world = None
        return result

    def _abandon_run(self) -> None:
        self._finish_run(reason="abandoned")
        self._to_menu()

    # ------------------------------------------------------------------ navegação

    def _make_menu(self) -> MenuState:
        return MenuState(
            self._to_map_select,
            self.stop,
            on_shop=self._to_shop,
            on_coop=self._to_coop_menu,
            on_encyclopedia=self._to_encyclopedia,
            on_dev_arena=self._to_dev_arena,
            balance=self.profile.balance,
            notice=self._profile_notice,
            on_options=self._to_settings,
        )

    def _save_preferences(self, preferences: dict) -> None:
        candidate = deepcopy(self.profile)
        candidate.preferences.update(preferences)
        try:
            self.profile_store.commit(self.profile, candidate)
        except OSError as error:
            logger.warning("Could not save options: %s", error)
        set_audio_volumes(self.profile.preferences.get("music_volume", .18),
                          self.profile.preferences.get("sfx_volume", 1.0))

    def _to_settings(self) -> None:
        assert self._machine is not None
        self._machine.change(SettingsState(
            self.profile.preferences, self._save_preferences, self._to_menu,
            self._toggle_fullscreen, lambda: self._display.fullscreen,
        ))

    def _to_menu(self) -> None:
        self._retry_rewards()
        assert self._machine is not None
        self._machine.change(self._make_menu())

    def _to_encyclopedia(self) -> None:
        assert self._machine is not None
        self._machine.change(EncyclopediaState(self.profile,self._to_menu))

    def _to_dev_arena(self) -> None:
        assert self._machine is not None
        # Training owns a separate event queue and is never an active credited run.
        self._machine.change(DevArenaState(
            self._pause_training, self._to_menu, self.config.window_size,
            controls=self.profile.preferences.get("controls"),
        ))

    def _pause_training(self, state: State) -> None:
        assert self._machine is not None
        self._machine.change(PausedState(state, self._resume, self._to_menu))

    def _to_shop(self) -> None:
        assert self._machine is not None
        self._machine.change(
            ShopState(
                self.profile,
                self._to_menu,
                lambda upgrade_id: purchase(self.profile, self.profile_store, upgrade_id),
            )
        )

    def _to_coop_menu(self) -> None:
        assert self._machine is not None
        self._machine.change(CoopMenuState(
            lambda: self._to_network_coop(host=True),
            lambda: self._to_network_coop(host=False),
            self._to_menu,
        ))

    def _to_network_coop(self, *, host: bool) -> None:
        assert self._machine is not None
        self._machine.change(NetworkCoopState(
            self.profile, self._to_menu, self._save_network_result,
            self.config.window_size, host=host, seed=self.config.seed,
            controls=self.profile.preferences.get("controls"),
        ))

    def _save_network_result(self, result: RunResult) -> None:
        self._pending_results[result.run_id] = result
        self._retry_rewards()

    def _to_map_select(self) -> None:
        assert self._machine is not None
        self._machine.change(MapSelectState(
            self._select_map, self._to_menu, self._selected_map,
            owned_weapons(self.profile), self._selected_weapon, self._select_weapon,
        ))

    def _select_weapon(self, weapon: str) -> None:
        if weapon not in owned_weapons(self.profile):
            raise ValueError("weapon not owned")
        self._selected_weapon = weapon

    def _make_player(self, position, weapon_name: str) -> Player:
        return Player(
            position=pygame.Vector2(position),
            owned_weapons=owned_weapons(self.profile),
            weapon_slot=next(i for i, weapon in enumerate(WEAPONS) if weapon.name == weapon_name),
        )

    def _select_map(self, map_id: str) -> None:
        if map_id not in MAPS:
            raise ValueError("unknown map")
        self._selected_map = map_id
        self._start()

    def _start(self) -> None:
        self._retry_rewards()
        self._events.clear()
        self._events.clear_subscribers()
        assert self._machine is not None
        definition = MAPS[self._selected_map]
        world = Match(
            map=definition,
            viewport=self.config.window_size,
            events=self._events,
            rng=random.Random(self.config.seed),
            base_modifiers=profile_modifiers(self.profile),
            player=self._make_player(definition.player_start, self._selected_weapon),
        )
        self._active_world = world
        playing = PlayingState(
            world,
            on_pause=self._pause,
            on_game_over=self._game_over,
            viewport=self.config.window_size,
            on_augment_choice=self._open_augment_choices,
            controls=self.profile.preferences.get("controls"),
        )
        self._machine.change(playing)

    def _pause(self, state: State) -> None:
        assert self._machine is not None
        self._machine.change(PausedState(state, self._resume, self._abandon_run))

    def _resume(self, target: State) -> None:
        assert self._machine is not None
        self._machine.change(target)

    def _open_augment_choices(self, playing: PlayingState) -> None:
        self._next_selection_or_resume(playing)

    def _next_selection_or_resume(self, playing: PlayingState) -> None:
        """Abre a próxima escolha pendente (nível ou bónus de ronda) ou retoma.

        Se não houver nenhum augment elegível, a escolha é dispensada: nunca se
        apresenta uma escolha impossível nem se bloqueia a partida.
        """
        assert self._machine is not None
        world = playing.world
        while (player_index := world.choice_player) is not None:
            offer = world.draw_offer(player_index=player_index)
            if offer.choices:
                self._machine.change(
                    AugmentSelectState(
                        playing,
                        world,
                        offer,
                        on_choose=lambda augment, index=player_index: self._augment_chosen(playing, augment, index),
                        player_index=player_index,
                        on_pause=self._pause,
                    )
                )
                return
            world.runners[player_index].progression.consume_choice()
            world.clear_offer(player_index)
        if self._machine.current is not playing:
            self._machine.change(playing)

    def _augment_chosen(self, playing: PlayingState, augment, player_index: int = 0) -> None:
        playing.world.choose_augment(augment, player_index)
        self._next_selection_or_resume(playing)

    def _game_over(self, world: Match) -> None:
        assert self._machine is not None
        result = self._finish_run(world, "death")
        self._machine.change(
            GameOverState(
                result,
                on_retry=self._start,
                on_menu=self._to_menu,
                balance=self.profile.balance,
                notice=self._profile_notice,
            )
        )

    def run(self, *, max_frames: int | None = None) -> None:
        if max_frames is not None and max_frames <= 0:
            raise ValueError("max_frames must be positive")
        machine = None
        try:
            pygame.display.init()
            pygame.font.init()
            try:
                pygame.mixer.init(buffer=512)
                pygame.mixer.set_num_channels(16)
            except pygame.error as error:
                logger.info("Audio unavailable: %s", error)
            self._display.open()
            screen = self._display.canvas
            assert screen is not None
            pygame.display.set_caption(self.config.title)
            catalog().preload()
            clock = pygame.time.Clock()
            machine = StateMachine(self._make_menu())
            self._machine = machine
            start_background_music()
            self._running = True
            frames = 0
            while self._running and (max_frames is None or frames < max_frames):
                dt = min(clock.tick(self.config.fps) / 1000, self.config.max_frame_seconds)
                old_mode = self._display.fullscreen
                for event in pygame.event.get():
                    event = self._display.map_event(event)
                    if event is None:
                        continue
                    if event.type == pygame.QUIT:
                        self.stop()
                    else:
                        machine.handle_event(event)
                    if not self._running:
                        break
                if not self._running:
                    break
                if self._display.fullscreen != old_mode:
                    clock.tick()
                    dt = 0.0
                machine.update(dt)
                machine.draw(screen)
                self._display.present()
                frames += 1
        finally:
            self._running = False
            try:
                self._finish_run()
                self._retry_rewards()
                if machine is not None:
                    machine.close()
                self._events.clear()
                self._events.clear_subscribers()
            finally:
                pygame.quit()

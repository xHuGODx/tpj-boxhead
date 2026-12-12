"""Per-player state within a run. Map, enemies and currency belong to the team."""
from collections.abc import Callable
from random import Random

from pygame import Vector2

from boxhead.game.augments.attributes import Modifiers
from boxhead.game.augments.catalog import AUGMENTS, Augment
from boxhead.game.augments.inventory import AugmentInventory
from boxhead.game.augments.offers import (
    DEFAULT_OFFER, Offer, OfferConfig, draw_offer, draw_prismatic_offer, draw_weapon_offer,
)
from boxhead.game.augments.behaviors import BEHAVIOR_TYPES, Behavior
from boxhead.game.weapons.effects import CombatEffects
from boxhead.game.player import Player
from boxhead.game.progression import Progression


class RunPlayer:
    def __init__(self, player: Player, base: Modifiers | None, index: int):
        self.index = index
        self.player = player
        self.inventory = AugmentInventory(base)
        player.set_modifiers(self.inventory.modifiers)
        self.progression = Progression(
            xp_multiplier=lambda: self.inventory.modifiers.xp_gain_multiplier
        )
        self.combat = CombatEffects(player_index=index)
        self.behaviors: dict[str, Behavior] = {}
        self.offer: Offer | None = None
        self.sync_behaviors()

    def draw_offer(self, rng: Random, growth_position: Callable[[], Vector2 | None],
                   config: OfferConfig = DEFAULT_OFFER) -> Offer:
        """Oferta para a próxima escolha pendente; respeita o que já foi adquirido."""
        if self.offer is None:
            weapons = [w.name for w in self.player.available_weapons]
            choice = self.progression.next_choice
            available = tuple(a for a in AUGMENTS
                              if not (a.id == "redline" and self.player.modifiers.crit_chance <= 0)
                              and not (a.id == "siege_frame" and growth_position() is None))
            if choice is not None and choice.prismatic_source is not None:
                self.offer = draw_prismatic_offer(available, self.inventory, weapons, rng)
            elif choice is not None and choice.weapon is not None:
                self.offer = draw_weapon_offer(available, self.inventory, weapons, choice.weapon, rng)
            else:
                self.offer = draw_offer(available, self.inventory, weapons, rng, config)
        return self.offer

    def choose_augment(self, augment: Augment, growth_position: Callable[[], Vector2 | None]) -> None:
        """Adquire o augment, recalcula os atributos e consome uma escolha pendente.

        Valida tudo antes de alterar o estado: uma chamada inválida não deixa o mundo
        a meio (por exemplo, augment adicionado sem escolha consumida).
        """
        if self.progression.pending_choices <= 0:
            raise ValueError("no pending choices")
        if self.offer is None or augment not in self.offer.choices:
            raise ValueError("augment does not belong to the current offer")
        weapons = [w.name for w in self.player.available_weapons]
        choice = self.progression.next_choice
        is_bonus = choice is not None and (
            choice.weapon is not None or choice.prismatic_source is not None
        )
        position = growth_position() if augment.id == "siege_frame" else None
        if augment.id == "siege_frame" and position is None:
            raise ValueError("no reachable space for Siege Frame")
        self.inventory.add(augment, weapons, ignore_stack_limit=is_bonus)
        self.player.set_modifiers(self.inventory.modifiers)
        if position is not None:
            self.player.position = position
        self.sync_behaviors()
        self.progression.consume_choice()
        self.offer = None

    def sync_behaviors(self) -> None:
        """Cria/atualiza os comportamentos concedidos pelos modificadores atuais."""
        for kind, level in self.inventory.modifiers.behaviors.items():
            behavior = self.behaviors.get(kind)
            if behavior is None:
                behavior = self.behaviors[kind] = BEHAVIOR_TYPES[kind](level)
                behavior.player_index = self.index
            else:
                behavior.set_level(level)  # mantém o estado (p. ex. o ângulo dos satélites)

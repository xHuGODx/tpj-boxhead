"""Per-player state within a run. Map, enemies and currency belong to the team."""
from boxhead.game.augments.attributes import Modifiers
from boxhead.game.augments.rules import AugmentInventory, Offer
from boxhead.game.augments.behaviors import Behavior
from boxhead.game.weapons.effects import CombatEffects
from boxhead.game.player import Player
from boxhead.game.progression import Progression


class RunPlayer:
    def __init__(self, player: Player, base: Modifiers | None, index: int):
        self.player = player
        self.inventory = AugmentInventory(base)
        player.set_modifiers(self.inventory.modifiers)
        self.progression = Progression(
            xp_multiplier=lambda: self.inventory.modifiers.xp_gain_multiplier
        )
        self.combat = CombatEffects(player_index=index)
        self.behaviors: dict[str, Behavior] = {}
        self.offer: Offer | None = None

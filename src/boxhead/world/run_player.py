"""Per-player state within a run. Map, enemies and currency belong to the team."""
from boxhead.world.attributes import Modifiers
from boxhead.world.augments import AugmentInventory, Offer
from boxhead.world.behaviors import Behavior
from boxhead.world.combat import CombatEffects
from boxhead.world.player import Player
from boxhead.world.progression import Progression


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

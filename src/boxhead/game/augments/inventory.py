"""Owned stacks, eligibility, and effective run modifiers."""
import copy
from collections.abc import Iterable, Iterator

from boxhead.game.augments.attributes import Modifiers
from boxhead.game.augments.catalog import Augment

class AugmentInventory:
    """Augments adquiridos nesta partida e os `Modifiers` que resultam deles.

    Os modificadores são sempre recalculados a partir de `base` (a base da partida,
    onde a loja vai aplicar as melhorias permanentes), por isso adquirir um augment
    nunca volta a aplicar efeitos já aplicados.
    """

    def __init__(self, base: Modifiers | None = None) -> None:
        self._base = copy.deepcopy(base) if base is not None else Modifiers()
        # Guarda os próprios `Augment` (não só ids): funciona com augments fora do catálogo
        # global, como os prismáticos de #15 ou os definidos em testes.
        self._owned: dict[str, tuple[Augment, int]] = {}
        self._modifiers = self._compute()

    @property
    def modifiers(self) -> Modifiers:
        return self._modifiers

    def stacks(self, augment_id: str) -> int:
        entry = self._owned.get(augment_id)
        return entry[1] if entry else 0

    def owned(self) -> Iterator[tuple[Augment, int]]:
        """Por ordem de aquisição."""
        yield from self._owned.values()

    def is_eligible(self, augment: Augment, available_weapons: Iterable[str], *,
                    ignore_stack_limit: bool = False) -> bool:
        if augment.weapon is not None and augment.weapon not in set(available_weapons):
            return False
        if any(self.stacks(required) == 0 for required in augment.requires):
            return False
        if any(self.stacks(other) > 0 for other in augment.incompatible_with):
            return False
        return not any(augment.id in owned.incompatible_with for owned, _ in self.owned())

    def add(self, augment: Augment, available_weapons: Iterable[str], *,
            ignore_stack_limit: bool = False) -> None:
        if not self.is_eligible(augment, available_weapons, ignore_stack_limit=ignore_stack_limit):
            raise ValueError(f"ineligible augment: {augment.id}")
        candidate = dict(self._owned)
        candidate[augment.id] = (augment, self.stacks(augment.id) + 1)
        modifiers = self._compute(candidate)
        self._owned = candidate
        self._modifiers = modifiers

    def _compute(self, owned=None) -> Modifiers:
        modifiers = copy.deepcopy(self._base)
        entries = self._owned if owned is None else owned
        for augment, stacks in entries.values():
            for _ in range(stacks):
                augment.effect.apply(modifiers)
        return modifiers

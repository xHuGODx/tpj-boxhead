"""Weapon selection, reserves and firing cadence for a single player."""
from collections.abc import Callable, Iterator
from boxhead.game.weapons.definitions import WeaponDef


class Arsenal:
    def __init__(
        self, weapons: tuple[WeaponDef, ...], owned_weapons: tuple[str, ...] = ("Pistol",),
        *, selected_slot: int = 0,
    ) -> None:
        self._weapons = {weapon.name: weapon for weapon in weapons}
        self._ammo = {weapon.name: weapon.starting_ammo for weapon in weapons
                      if weapon.name in owned_weapons}

        self._slots = weapons
        self._selected_slot = selected_slot
        self._cooldowns = dict.fromkeys(self._weapons, 0.0)

    @property
    def selected_slot(self) -> int:
        return self._selected_slot

    @property
    def selected_weapon(self) -> WeaponDef:
        return self._slots[self._selected_slot]

    def select(self, slot: int) -> None:
        if 0 <= slot < len(self._slots) and self.is_unlocked(self._slots[slot].name):
            self._selected_slot = slot

    def reset_cooldowns(self) -> None:
        self._cooldowns = dict.fromkeys(self._weapons, 0.0)

    def remaining_cooldown(self) -> float:
        return self._cooldowns[self.selected_weapon.name]

    def can_fire(self) -> bool:
        return self.remaining_cooldown() <= 0.0 and self.ammo(self.selected_weapon.name) > 0

    def try_fire(self, weapon: WeaponDef) -> bool:
        if not self.can_fire() or not self.consume(weapon.name):
            return False
        self._cooldowns[weapon.name] += weapon.cooldown
        return True

    def held_shots(
        self, dt: float, held: bool, try_fire: Callable[[], WeaponDef | None],
    ) -> Iterator[tuple[WeaponDef, float]]:
        """Yield each shot with the time left in the current tick upon firing."""
        name = self.selected_weapon.name
        if not held:
            self._cooldowns[name] = max(0.0, self._cooldowns[name] - dt)
            return
        remaining = dt
        while self.ammo(name) > 0 and self._cooldowns[name] <= remaining:
            remaining -= self._cooldowns[name]
            self._cooldowns[name] = 0.0
            weapon = try_fire()
            if weapon is None:
                break
            yield weapon, remaining
        self._cooldowns[name] = max(0.0, self._cooldowns[name] - remaining)

    def is_unlocked(self, name: str) -> bool:
        return name in self._ammo

    def ammo(self, name: str) -> int:
        return self._ammo.get(name, 0)

    def consume(self, name: str) -> bool:
        if self.ammo(name) <= 0:
            return False
        self._ammo[name] -= 1
        return True

    def replenish(self) -> bool:
        """Uma caixa abastece cada arma desbloqueada; devolve se deu munições."""
        changed = False
        for name, current in self._ammo.items():
            weapon = self._weapons[name]
            amount = min(weapon.max_ammo, current + weapon.pickup_ammo)
            changed = changed or amount > current
            self._ammo[name] = amount
        return changed

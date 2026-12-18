"""Draw normal, weapon and prismatic offers from the catalogue."""
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import isfinite

from boxhead.game.augments.catalog import Augment, Rarity, validate_catalog
from boxhead.game.augments.inventory import AugmentInventory

@dataclass(frozen=True)
class OfferConfig:
    """Probabilidades iniciais (propostas, ajustáveis com playtests): 60/30/10."""

    weights: tuple[tuple[Rarity, float], ...] = (
        (Rarity.GRAY, 60),
        (Rarity.GOLD, 30),
        (Rarity.PRISMATIC, 10),
    )
    size: int = 3
    # Se a raridade sorteada não tiver opções suficientes, tenta estas por ordem.
    fallback: tuple[tuple[Rarity, tuple[Rarity, ...]], ...] = (
        (Rarity.GRAY, (Rarity.GOLD, Rarity.PRISMATIC)),
        (Rarity.GOLD, (Rarity.GRAY, Rarity.PRISMATIC)),
        (Rarity.PRISMATIC, (Rarity.GOLD, Rarity.GRAY)),
    )

    def __post_init__(self) -> None:
        if isinstance(self.size, bool) or not isinstance(self.size, int) or not 1 <= self.size <= 3:
            raise ValueError("an offer must contain one to three choices")
        keys = [r for r, _ in self.weights]
        values = [w for _, w in self.weights]
        if (not keys or len(set(keys)) != len(keys)
                or any(not isinstance(r, Rarity) for r in keys)
                or any(not isinstance(w, (int, float)) or isinstance(w, bool)
                       or not isfinite(w) or w < 0 for w in values)
                or not isfinite(sum(values)) or sum(values) <= 0):
            raise ValueError("invalid rarity weights")
        fallback_keys = [r for r, _ in self.fallback]
        if len(set(fallback_keys)) != len(fallback_keys):
            raise ValueError("duplicate fallback chains")
        for rarity, chain in self.fallback:
            if (not isinstance(rarity, Rarity) or rarity in chain or len(set(chain)) != len(chain)
                    or any(not isinstance(r, Rarity) for r in chain)):
                raise ValueError("invalid fallback chain")


DEFAULT_OFFER = OfferConfig()


@dataclass(frozen=True)
class Offer:
    choices: tuple[Augment, ...]
    rolled: Rarity  # raridade sorteada
    used: Rarity | None  # raridade realmente usada; None = oferta mista (fallback final)


def draw_weapon_offer(
    catalog: Sequence[Augment], inventory: AugmentInventory,
    available_weapons: Iterable[str], weapon: str, rng: random.Random,
) -> Offer:
    """O bónus de ronda oferece augments da arma equipada pelo jogador.

    Todos os augments podem acumular sem limite, incluindo nos level-ups.
    """
    weapons = tuple(available_weapons)
    pool = [augment for augment in catalog
            if augment.weapon == weapon and augment.rarity is Rarity.GRAY
            and inventory.is_eligible(augment, weapons, ignore_stack_limit=True)]
    return Offer(tuple(rng.sample(pool, min(3, len(pool)))), Rarity.GRAY, Rarity.GRAY)


def draw_prismatic_offer(
    catalog: Sequence[Augment], inventory: AugmentInventory,
    available_weapons: Iterable[str], rng: random.Random,
) -> Offer:
    """Guaranteed purple reward; bonus stacks remain available in endless runs."""
    weapons = tuple(available_weapons)
    pool = [augment for augment in catalog
            if augment.rarity is Rarity.PRISMATIC
            and inventory.is_eligible(augment, weapons, ignore_stack_limit=True)]
    return Offer(tuple(rng.sample(pool, min(3, len(pool)))),
                 Rarity.PRISMATIC, Rarity.PRISMATIC)


def draw_offer(
    catalog: Sequence[Augment],
    inventory: AugmentInventory,
    available_weapons: Iterable[str],
    rng: random.Random,
    config: OfferConfig = DEFAULT_OFFER,
) -> Offer:
    """Sorteia uma raridade e apresenta `size` augments distintos dessa raridade.

    Fallback, por ordem:
      1. a raridade sorteada, se tiver `size` opções elegíveis;
      2. a primeira raridade da sua cadeia de fallback com `size` opções;
      3. oferta mista: as opções elegíveis disponíveis, a começar pela raridade sorteada
         e seguindo a cadeia, até `size`;
      4. sem nenhuma opção elegível: oferta vazia (quem chama dispensa a escolha).
    Nunca devolve uma escolha impossível, nem repetidos.
    """
    validate_catalog(catalog)
    weapons = tuple(available_weapons)
    by_rarity: dict[Rarity, list[Augment]] = {r: [] for r in Rarity}
    for augment in catalog:
        if inventory.is_eligible(augment, weapons):
            by_rarity[augment.rarity].append(augment)

    rarities = [r for r, _ in config.weights]
    rolled = rng.choices(rarities, weights=[w for _, w in config.weights])[0]
    order = [rolled, *dict(config.fallback).get(rolled, ())]

    for rarity in order:
        pool = by_rarity[rarity]
        if len(pool) >= config.size:
            return Offer(tuple(rng.sample(pool, config.size)), rolled, rarity)

    choices: list[Augment] = []
    for rarity in order:
        pool = list(by_rarity[rarity])
        rng.shuffle(pool)
        choices.extend(pool[: config.size - len(choices)])
        if len(choices) == config.size:
            break
    return Offer(tuple(choices), rolled, None)

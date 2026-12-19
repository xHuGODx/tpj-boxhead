"""Loja: compra melhorias permanentes com a moeda do perfil (só se compra aqui)."""

from __future__ import annotations

from collections.abc import Callable

import pygame

from boxhead.core.state import State
from boxhead.profile import Profile
from boxhead.rendering.catalog import catalog
from boxhead.rendering.sprites import SpritePainter
from boxhead.rendering.icons import shop_icon
from boxhead.shop import UPGRADES, PurchaseResult, UpgradeDef


MESSAGES = {
    PurchaseResult.BOUGHT: "Purchased!",
    PurchaseResult.INSUFFICIENT_FUNDS: "Not enough coins.",
    PurchaseResult.MAX_LEVEL: "Already at maximum level.",
    PurchaseResult.UNKNOWN: "Unknown upgrade.",
    PurchaseResult.SAVE_FAILED: "Could not save. Purchase cancelled.",
}


def cost_label(upgrade: UpgradeDef, level: int) -> str:
    if upgrade.weapon and level > 0:
        return "OWNED"
    return "MAX" if level >= upgrade.max_level else f"{upgrade.cost(level)} coins"


def level_label(upgrade: UpgradeDef, level: int) -> str:
    if upgrade.weapon:
        return "Permanent unlock"
    return f"Level {level}/{upgrade.max_level}"


class ShopState(State):
    def __init__(
        self,
        profile: Profile,
        on_back: Callable[[], None],
        purchase: Callable[[str], PurchaseResult],
        upgrades: tuple[UpgradeDef, ...] = UPGRADES,
    ) -> None:
        self._profile = profile
        self._on_back = on_back
        self._purchase_upgrade = purchase
        self._upgrades = upgrades
        self._cursor = 0
        self._message = ""
        self._message_ok = True

    @property
    def cursor(self) -> int:
        return self._cursor

    @property
    def message(self) -> str:
        return self._message

    def enter(self) -> None:
        self._title = pygame.font.Font(None, 72)
        self._body = pygame.font.Font(None, 34)
        self._small = pygame.font.Font(None, 24)
        self._painter = SpritePainter(catalog())
        self._painter.prepare(["shop/shop_upgrades.png", "augments/augment_icons.png", "weapons/weapon_icons.png"])

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        count = len(self._upgrades)
        if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self._on_back()
        elif event.key in (pygame.K_UP, pygame.K_LEFT, pygame.K_w, pygame.K_a):
            self._cursor = (self._cursor - 1) % count
        elif event.key in (pygame.K_DOWN, pygame.K_RIGHT, pygame.K_s, pygame.K_d):
            self._cursor = (self._cursor + 1) % count
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self._purchase(self._upgrades[self._cursor])

    def _purchase(self, upgrade: UpgradeDef) -> None:
        result = self._purchase_upgrade(upgrade.id)
        self._message_ok = result is PurchaseResult.BOUGHT
        self._message = MESSAGES[result]

    def update(self, dt: float) -> None:
        pass

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill((16, 20, 27))
        width, height = surface.get_size()
        title = self._title.render("UPGRADE SHOP", True, (235, 77, 76))
        surface.blit(title, title.get_rect(midtop=(width // 2, 28)))

        balance_rect = pygame.Rect(0, 0, 190, 44)
        balance_rect.topright = (width - 28, 34)
        pygame.draw.rect(surface, (39, 46, 58), balance_rect, border_radius=12)
        coins = self._body.render(f"{self._profile.balance} COINS", True, (255, 220, 120))
        surface.blit(coins, coins.get_rect(center=balance_rect.center))

        columns = 2 if width >= 1050 else 1
        gap = 16
        margin_x = 42
        available_w = width - margin_x * 2
        card_w = (available_w - gap * (columns - 1)) // columns
        card_h = 112 if columns == 2 else 104
        top = 118
        rows_visible = max(1, (height - top - 92) // (card_h + gap))
        visible_count = rows_visible * columns
        first = min(max(0, (self._cursor // columns - rows_visible + 1) * columns),
                    max(0, len(self._upgrades) - visible_count))
        end = min(len(self._upgrades), first + visible_count)

        for index in range(first, end):
            upgrade = self._upgrades[index]
            level = self._profile.level(upgrade.id)
            col = (index - first) % columns
            row = (index - first) // columns
            rect = pygame.Rect(margin_x + col * (card_w + gap),
                               top + row * (card_h + gap), card_w, card_h)
            selected = index == self._cursor
            maxed = level >= upgrade.max_level
            affordable = maxed or self._profile.balance >= upgrade.cost(level)

            pygame.draw.rect(surface, (28, 36, 48), rect, border_radius=14)
            border = (255, 207, 100) if selected else (57, 69, 85)
            pygame.draw.rect(surface, border, rect, 2 if selected else 1, border_radius=14)

            icon_key, icon = shop_icon(upgrade.id)
            self._painter.blit(surface, icon_key, (rect.x + 38, rect.y + 38), (48, 48), icon)

            name = self._body.render(upgrade.name, True, (239, 242, 247))
            surface.blit(name, (rect.x + 76, rect.y + 13))
            desc_text = upgrade.description
            max_desc_width = max(100, card_w - 100)
            desc = self._small.render(desc_text, True, (158, 170, 186))
            if desc.get_width() > max_desc_width:
                while desc_text and self._small.size(desc_text + "…")[0] > max_desc_width:
                    desc_text = desc_text[:-1]
                desc = self._small.render(desc_text.rstrip() + "…", True, (158, 170, 186))
            surface.blit(desc, (rect.x + 76, rect.y + 46))

            status = self._small.render(level_label(upgrade, level), True, (146, 160, 178))
            surface.blit(status, (rect.x + 76, rect.y + 75))

            price_color = ((120, 200, 140) if maxed else
                           (255, 220, 120) if affordable else (220, 118, 112))
            price = self._body.render(cost_label(upgrade, level), True, price_color)
            surface.blit(price, price.get_rect(bottomright=(rect.right - 16, rect.bottom - 12)))

        if self._message:
            color = (120, 200, 140) if self._message_ok else (240, 150, 100)
            message = self._body.render(self._message, True, color)
            surface.blit(message, message.get_rect(center=(width // 2, height - 58)))

        count = self._small.render(f"{self._cursor + 1} / {len(self._upgrades)}", True,
                                   (145, 158, 176))
        surface.blit(count, count.get_rect(midbottom=(width // 2, height - 18)))

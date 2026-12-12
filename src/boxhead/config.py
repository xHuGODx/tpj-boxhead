"""Configuração imutável da aplicação; sem estado global de partida."""

from dataclasses import dataclass
from pathlib import Path

_PACKAGE_DIR = Path(__file__).resolve().parent
_PACKAGED_ASSETS = _PACKAGE_DIR / "data"
ASSETS_ROOT = _PACKAGED_ASSETS if _PACKAGED_ASSETS.exists() else _PACKAGE_DIR.parents[1] / "assets"


@dataclass(frozen=True)
class AppConfig:
    title: str = "Boxhead | TPJ"
    window_size: tuple[int, int] = (1100, 700)
    fps: int = 60
    max_frame_seconds: float = 0.1
    seed: int | None = None  # None = aleatório; um valor fixo torna a partida reproduzível
    profile_path: Path | None = None  # None = ~/.boxhead/profile.json (ou $BOXHEAD_HOME)
    fullscreen: bool | None = None  # None usa a preferência guardada

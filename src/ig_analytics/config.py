"""Project paths and runtime settings."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO_ROOT / "data"
CACHE_DIR = REPO_ROOT / "cache"
PRICES_CACHE_DIR = CACHE_DIR / "prices"

load_dotenv(REPO_ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    """Runtime settings, derived from env vars + project layout."""

    repo_root: Path = REPO_ROOT
    data_dir: Path = DATA_DIR
    cache_dir: Path = CACHE_DIR
    prices_cache_dir: Path = PRICES_CACHE_DIR
    base_currency: str = "GBP"
    polygon_api_key: str | None = field(default_factory=lambda: os.getenv("POLYGON_API_KEY"))
    hfdata_api_key: str | None = field(default_factory=lambda: os.getenv("HFDATA_API_KEY"))

    def ensure_dirs(self) -> None:
        """Create cache directories if missing."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.prices_cache_dir.mkdir(parents=True, exist_ok=True)


def find_csv(prefix: str, settings: Settings | None = None) -> Path:
    """Locate the most recent IG CSV by filename prefix (case-insensitive)."""
    settings = settings or Settings()
    matches = sorted(
        p for p in settings.data_dir.glob("*.csv") if p.name.lower().startswith(prefix.lower())
    )
    if not matches:
        raise FileNotFoundError(
            f"No CSV starting with '{prefix}' found in {settings.data_dir}"
        )
    return matches[-1]

"""Shared pytest fixtures."""
from __future__ import annotations

from pathlib import Path

import pytest

from ig_analytics.config import Settings


@pytest.fixture(scope="session")
def real_settings() -> Settings:
    """Settings pointing at the real `data/` directory in the repo."""
    return Settings()


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent

import os

import pytest

# Tests must never depend on a developer's .env: force fake mode before any
# src import reads Settings.
os.environ.setdefault("MODEL_MODE", "fake")

from src.core.config import Settings, get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_settings_cache():
    """`get_settings` is cached for the process; tests must not inherit each
    other's configuration."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def settings() -> Settings:
    """Settings that do not depend on a `.env` being present."""
    return Settings(model_mode="fake")

import pytest

from src.core.config import Settings, get_settings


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
    return Settings(
        llm_provider="anthropic",
        llm_api_key="test-key",
        llm_model_id="test-model",
    )

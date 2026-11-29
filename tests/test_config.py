"""Settings defaults keep development safe: no live AI spend unless explicitly enabled."""

import pytest

from app.config import AIR_FIXTURE_PATH, SAMPLES_DIR, Settings, get_settings


def test_defaults_never_spend_ai_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODE", raising=False)
    settings = Settings(_env_file=None)
    assert settings.llm_mode == "mock"
    assert settings.groq_api_key == ""


def test_env_overrides_are_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AQ_MODE", "fixture")
    assert Settings(_env_file=None).aq_mode == "fixture"
    monkeypatch.setenv("AQ_MODE", "satellite")
    with pytest.raises(ValueError, match="aq_mode"):
        Settings(_env_file=None)


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_sample_paths_live_in_samples_dir() -> None:
    assert AIR_FIXTURE_PATH.parent == SAMPLES_DIR

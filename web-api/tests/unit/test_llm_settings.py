"""Chat provider config: Settings validation and app.llm.get_chat_model() wiring."""

import pytest
from pydantic import SecretStr, ValidationError

import app.llm as llm
from app.settings import Settings, get_settings


def _settings(**overrides) -> Settings:
    base = get_settings().model_dump()
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_ollama_needs_no_api_key():
    settings = _settings(chat_provider="ollama", chat_api_key=None)
    assert settings.chat_provider == "ollama"


@pytest.mark.parametrize("provider", ["anthropic", "openai", "google_genai"])
def test_closed_source_provider_requires_api_key(provider):
    with pytest.raises(ValidationError, match="CHAT_API_KEY is required"):
        _settings(chat_provider=provider, chat_api_key=None)
    with pytest.raises(ValidationError, match="CHAT_API_KEY is required"):
        _settings(chat_provider=provider, chat_api_key=SecretStr(""))


@pytest.mark.parametrize("provider", ["anthropic", "openai", "google_genai"])
def test_closed_source_provider_accepts_api_key(provider):
    settings = _settings(chat_provider=provider, chat_api_key=SecretStr("sk-test"))
    assert settings.chat_provider == provider


def test_unknown_provider_is_rejected():
    with pytest.raises(ValidationError, match="Unsupported CHAT_PROVIDER 'foo'"):
        _settings(chat_provider="foo")


def test_api_key_is_masked_in_settings_repr():
    settings = _settings(chat_provider="anthropic", chat_api_key=SecretStr("sk-secret-value"))
    assert "sk-secret-value" not in repr(settings)
    assert "sk-secret-value" not in str(settings.model_dump())


def _capture_init_chat_model(monkeypatch, settings: Settings) -> dict:
    captured: dict = {}

    def fake_init_chat_model(model, *, model_provider, **kwargs):
        captured.update(model=model, model_provider=model_provider, kwargs=kwargs)
        return object()

    monkeypatch.setattr(llm, "get_settings", lambda: settings)
    monkeypatch.setattr(llm, "init_chat_model", fake_init_chat_model)
    llm.get_chat_model.cache_clear()
    llm.get_chat_model()
    llm.get_chat_model.cache_clear()
    return captured


def test_get_chat_model_passes_base_url_for_ollama_only(monkeypatch):
    settings = _settings(chat_provider="ollama", chat_model="gemma4:e2b-it-qat", chat_temperature=0.3)
    captured = _capture_init_chat_model(monkeypatch, settings)
    assert captured["model"] == "gemma4:e2b-it-qat"
    assert captured["model_provider"] == "ollama"
    assert captured["kwargs"] == {"temperature": 0.3, "base_url": settings.ollama_url}


def test_get_chat_model_passes_api_key_for_closed_source(monkeypatch):
    key = SecretStr("sk-test")
    settings = _settings(chat_provider="anthropic", chat_model="claude-sonnet-5-5", chat_api_key=key)
    captured = _capture_init_chat_model(monkeypatch, settings)
    assert captured["model_provider"] == "anthropic"
    assert "base_url" not in captured["kwargs"]
    assert captured["kwargs"]["api_key"] == key


def test_validation_error_does_not_echo_the_api_key():
    with pytest.raises(ValidationError) as exc_info:
        _settings(chat_provider="foo", chat_api_key="sk-should-not-appear")
    assert "sk-should-not-appear" not in str(exc_info.value)

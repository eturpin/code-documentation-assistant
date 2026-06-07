from app.config import settings
from app.context import DEFAULT_WINDOW, context_window


def test_override_wins(monkeypatch):
    monkeypatch.setattr(settings, "context_tokens", 12345)
    context_window.cache_clear()
    assert context_window("openai:anything") == 12345


def test_unknown_provider_falls_back(monkeypatch):
    monkeypatch.setattr(settings, "context_tokens", None)
    monkeypatch.setattr(settings, "openai_base_url", None)
    context_window.cache_clear()
    assert context_window("openai:mystery-model") == DEFAULT_WINDOW

"""Offline tests for the experimental Grok provider factory."""
from backend.app.llm import provider_factory
from backend.app.llm.mock_provider import MockLLMProvider
from backend.app.llm.openai_provider import OpenAIProvider


def test_grok_uses_xai_endpoint(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "llm_provider", "grok")
    monkeypatch.setattr(provider_factory.settings, "xai_api_key", "synthetic-test-key")
    monkeypatch.setattr(provider_factory.settings, "xai_model", "synthetic-model-id")
    provider = provider_factory.get_llm_provider()
    assert isinstance(provider, OpenAIProvider)
    assert provider.api_key == "synthetic-test-key"
    assert provider.model == "synthetic-model-id"
    assert provider.base_url == "https://api.x.ai/v1"
    assert provider._client is None


def test_grok_without_key_uses_mock(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "llm_provider", "grok")
    monkeypatch.setattr(provider_factory.settings, "xai_api_key", "")
    monkeypatch.setattr(provider_factory.settings, "xai_model", "synthetic-model-id")
    assert isinstance(provider_factory.get_llm_provider(), MockLLMProvider)


def test_grok_without_model_uses_mock(monkeypatch):
    monkeypatch.setattr(provider_factory.settings, "llm_provider", "grok")
    monkeypatch.setattr(provider_factory.settings, "xai_api_key", "synthetic-test-key")
    monkeypatch.setattr(provider_factory.settings, "xai_model", "")
    assert isinstance(provider_factory.get_llm_provider(), MockLLMProvider)

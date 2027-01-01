"""Unit tests for Hindsight-Grok configuration."""

from hindsight_grok import configure, get_config, reset_config
from hindsight_grok.config import DEFAULT_GROK_API_BASE, DEFAULT_HINDSIGHT_API_URL


def test_configure_defaults(monkeypatch):
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    cfg = configure()
    assert cfg.hindsight_api_url == DEFAULT_HINDSIGHT_API_URL
    assert cfg.grok_api_base == DEFAULT_GROK_API_BASE
    assert cfg.api_key is None
    assert cfg.xai_api_key is None
    assert get_config() is cfg


def test_configure_reads_env(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_env")
    monkeypatch.setenv("XAI_API_KEY", "xai_env")
    cfg = configure()
    assert cfg.api_key == "hsk_env"
    assert cfg.xai_api_key == "xai_env"


def test_explicit_keys_override_env(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_env")
    monkeypatch.setenv("XAI_API_KEY", "xai_env")
    cfg = configure(api_key="hsk_explicit", xai_api_key="xai_explicit")
    assert cfg.api_key == "hsk_explicit"
    assert cfg.xai_api_key == "xai_explicit"


def test_grok_api_base_strips_trailing_slash():
    cfg = configure(grok_api_base="https://api.grok.com/v1/")
    assert cfg.grok_api_base == "https://api.grok.com/v1"


def test_reset_config():
    configure(api_key="hsk_x")
    reset_config()
    assert get_config() is None

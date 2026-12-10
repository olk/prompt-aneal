"""Config tests: file load, env expansion, CONFIG_PATH override, fallback."""

import json
from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from prompt_service.config import ConfigManager
from prompt_service.settings import Settings


@pytest.fixture(autouse=True)
def _fresh_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("CONFIG_PATH", raising=False)
    ConfigManager.clear_cache()
    yield
    ConfigManager.clear_cache()


def test_default_config_disables_inference() -> None:
    settings = Settings.from_env()
    assert settings.inference_enabled is False
    assert settings.llm_provider == "openai"
    assert settings.llm_temperature == 0.1
    assert settings.llm_top_p == 1.0
    assert settings.llm_top_k == 20
    assert settings.llm_reasoning_effort == ""
    assert settings.port == 8000


def test_env_expansion_enables_inference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_BASE_URL", "http://llm.test")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_TEMPERATURE", "0.5")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_TOP_K", "7")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_REASONING_EFFORT", "high")
    settings = Settings.from_env()
    assert settings.inference_enabled is True
    assert settings.llm_model == "gpt-4o-mini"
    assert settings.llm_temperature == 0.5
    assert settings.llm_top_k == 7
    assert settings.llm_reasoning_effort == "high"


def test_model_without_base_url_enables_inference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_MODEL", "gpt-4o-mini")
    monkeypatch.delenv("PROMPT_SERVICE_LLM_BASE_URL", raising=False)
    settings = Settings.from_env()
    assert settings.inference_enabled is True
    assert settings.llm_base_url == ""


def test_invalid_reasoning_effort_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_REASONING_EFFORT", "bogus")
    with pytest.raises(ValidationError):
        Settings.from_env()


def test_reasoning_effort_default_spelling_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_REASONING_EFFORT", "default")
    with pytest.raises(ValidationError):
        Settings.from_env()


def test_config_path_override(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = {
        "generator": {
            "provider": "anthropic",
            "config": {"model": "claude-x", "base_url": "http://llm.test"},
        },
        "port": 9000,
    }
    path = tmp_path / "custom.json"
    path.write_text(json.dumps(cfg))
    monkeypatch.setenv("CONFIG_PATH", str(path))
    settings = Settings.from_env()
    assert settings.llm_provider == "anthropic"
    assert settings.llm_model == "claude-x"
    assert settings.port == 9000


def test_missing_config_falls_back_to_env(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONFIG_PATH", str(tmp_path / "absent.json"))
    monkeypatch.setenv("PROMPT_SERVICE_LLM_MODEL", "m")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_BASE_URL", "http://llm.test")
    monkeypatch.setenv("PROMPT_SERVICE_LLM_REASONING_EFFORT", "low")
    settings = Settings.from_env()
    assert settings.inference_enabled is True
    assert settings.llm_model == "m"
    assert settings.llm_reasoning_effort == "low"


def test_load_config_missing_file_raises(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONFIG_PATH", str(tmp_path / "absent.json"))
    with pytest.raises(FileNotFoundError):
        ConfigManager.load_config()


def test_load_config_invalid_json_raises(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{nope")
    monkeypatch.setenv("CONFIG_PATH", str(path))
    with pytest.raises(ValueError, match="Invalid JSON"):
        ConfigManager.load_config()


def test_response_format_defaults_to_json_object(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PROMPT_SERVICE_LLM_RESPONSE_FORMAT", raising=False)
    assert Settings.from_env().llm_response_format == "json_object"


def test_invalid_response_format_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_RESPONSE_FORMAT", "yaml")
    with pytest.raises(ValidationError):
        Settings.from_env()


def test_response_format_off_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_LLM_RESPONSE_FORMAT", "off")
    assert Settings.from_env().llm_response_format == "off"


def test_env_only_fallback_defaults_response_format(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROMPT_SERVICE_LLM_RESPONSE_FORMAT", raising=False)
    monkeypatch.setenv("CONFIG_PATH", str(tmp_path / "absent.json"))
    assert Settings.from_env().llm_response_format == "json_object"

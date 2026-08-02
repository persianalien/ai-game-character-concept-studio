from __future__ import annotations

from types import SimpleNamespace

import pytest

from character_studio.deepseek_service import (
    DEFAULT_DEEPSEEK_MODEL,
    DeepSeekConnectionError,
    DeepSeekInvalidJsonError,
    DeepSeekProfileService,
    DeepSeekProfileValidationError,
    DeepSeekSettings,
    DeepSeekTimeoutError,
    MissingDeepSeekApiKeyError,
)
from character_studio.generator import CharacterInput


class FakeCompletions:
    def __init__(self, content: str) -> None:
        self.content = content
        self.kwargs: dict[str, object] | None = None

    def create(self, **kwargs: object) -> object:
        self.kwargs = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.content),
                )
            ]
        )


class FakeClient:
    def __init__(self, content: str) -> None:
        self.completions = FakeCompletions(content)
        self.chat = SimpleNamespace(completions=self.completions)


class RaisingCompletions:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def create(self, **kwargs: object) -> object:
        raise self.exc


class RaisingClient:
    def __init__(self, exc: Exception) -> None:
        self.chat = SimpleNamespace(completions=RaisingCompletions(exc))


def sample_input() -> CharacterInput:
    return CharacterInput(
        idea="A retired moon knight who protects a floating market",
        genre="Fantasy RPG",
        role="Mentor",
        personality_traits="brave, dry humor, protective",
        art_style="Painterly Concept Art",
        preferred_colors="silver, teal, midnight blue",
    )


def valid_profile_json() -> str:
    return """
    {
      "name": "Seren Moonstall",
      "role": "Mentor in a Fantasy RPG",
      "personality": "brave, dry humor, protective",
      "short_background": "A former knight guards the floating market after losing her order.",
      "speaking_style": "calm, concise, and edged with dry jokes",
      "strengths": ["Protects civilians", "Reads magical threats", "Guides young heroes"],
      "weaknesses": ["Avoids royal politics", "Carries old guilt"],
      "visual_description": "Painterly concept art with silver, teal, and midnight blue armor.",
      "positive_image_prompt": "Seren Moonstall, Fantasy RPG Mentor, Painterly Concept Art, silver, teal, midnight blue",
      "negative_image_prompt": "blurry, watermark, extra limbs, bad anatomy"
    }
    """


def test_deepseek_service_parses_valid_profile_without_network() -> None:
    client = FakeClient(valid_profile_json())
    settings = DeepSeekSettings(api_key="test-key")

    profile = DeepSeekProfileService(settings=settings, client=client).create_profile(sample_input())

    assert profile.name == "Seren Moonstall"
    assert profile.strengths == ["Protects civilians", "Reads magical threats", "Guides young heroes"]
    assert client.completions.kwargs is not None
    assert client.completions.kwargs["model"] == DEFAULT_DEEPSEEK_MODEL
    assert client.completions.kwargs["response_format"] == {"type": "json_object"}
    assert client.completions.kwargs["timeout"] == 30.0


def test_deepseek_service_rejects_invalid_json_without_raw_response() -> None:
    client = FakeClient("not json")
    settings = DeepSeekSettings(api_key="test-key")

    with pytest.raises(DeepSeekInvalidJsonError, match="invalid JSON"):
        DeepSeekProfileService(settings=settings, client=client).create_profile(sample_input())


def test_deepseek_service_rejects_invalid_profile_shape() -> None:
    client = FakeClient('{"name": "Only Name"}')
    settings = DeepSeekSettings(api_key="test-key")

    with pytest.raises(DeepSeekProfileValidationError, match="expected structure"):
        DeepSeekProfileService(settings=settings, client=client).create_profile(sample_input())


def test_deepseek_service_maps_timeout_to_safe_error() -> None:
    settings = DeepSeekSettings(api_key="test-key")
    client = RaisingClient(TimeoutError("raw timeout details"))

    with pytest.raises(DeepSeekTimeoutError, match="timed out"):
        DeepSeekProfileService(settings=settings, client=client).create_profile(sample_input())


def test_deepseek_service_maps_connection_failure_to_safe_error() -> None:
    settings = DeepSeekSettings(api_key="test-key")
    client = RaisingClient(ConnectionError("raw connection details"))

    with pytest.raises(DeepSeekConnectionError, match="Could not connect"):
        DeepSeekProfileService(settings=settings, client=client).create_profile(sample_input())


def test_settings_require_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)

    with pytest.raises(MissingDeepSeekApiKeyError, match="DEEPSEEK_API_KEY"):
        DeepSeekSettings.from_env()


def test_settings_reject_placeholder_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "replace-with-your-deepseek-api-key")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)

    with pytest.raises(MissingDeepSeekApiKeyError, match="real DEEPSEEK_API_KEY"):
        DeepSeekSettings.from_env()

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from json import JSONDecodeError
from typing import Any, Protocol

from openai import APIConnectionError, APITimeoutError, OpenAI, OpenAIError

from character_studio.models import (
    CharacterInput,
    CharacterProfile,
    character_profile_from_dict,
)


DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"
PLACEHOLDER_API_KEYS = {
    "replace-with-your-deepseek-api-key",
    "your-real-deepseek-api-key",
    "your-deepseek-api-key",
}


class DeepSeekError(RuntimeError):
    """Base class for user-safe DeepSeek integration errors."""


class MissingDeepSeekApiKeyError(DeepSeekError):
    pass


class DeepSeekConnectionError(DeepSeekError):
    pass


class DeepSeekTimeoutError(DeepSeekError):
    pass


class DeepSeekInvalidJsonError(DeepSeekError):
    pass


class DeepSeekProfileValidationError(DeepSeekError):
    pass


class _ChatCompletions(Protocol):
    def create(self, **kwargs: Any) -> Any:
        ...


class _Chat(Protocol):
    completions: _ChatCompletions


class _OpenAICompatibleClient(Protocol):
    chat: _Chat


@dataclass(frozen=True)
class DeepSeekSettings:
    api_key: str
    model: str = DEFAULT_DEEPSEEK_MODEL
    base_url: str = DEEPSEEK_BASE_URL
    timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls) -> "DeepSeekSettings":
        api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not api_key or api_key.lower() in PLACEHOLDER_API_KEYS:
            raise MissingDeepSeekApiKeyError(
                "DeepSeek mode requires a real DEEPSEEK_API_KEY in your environment or .env file."
            )

        model = os.getenv("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL).strip()
        return cls(api_key=api_key, model=model or DEFAULT_DEEPSEEK_MODEL)


class DeepSeekProfileService:
    def __init__(
        self,
        settings: DeepSeekSettings,
        client: _OpenAICompatibleClient | None = None,
    ) -> None:
        self._settings = settings
        self._client = client or OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout_seconds,
        )

    def create_profile(self, character_input: CharacterInput) -> CharacterProfile:
        try:
            response = self._client.chat.completions.create(
                model=self._settings.model,
                messages=[
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": _user_prompt(character_input)},
                ],
                response_format={"type": "json_object"},
                temperature=0.7,
                timeout=self._settings.timeout_seconds,
            )
        except APITimeoutError as exc:
            raise DeepSeekTimeoutError(
                "DeepSeek did not respond before the request timed out. Please try again."
            ) from exc
        except TimeoutError as exc:
            raise DeepSeekTimeoutError(
                "DeepSeek did not respond before the request timed out. Please try again."
            ) from exc
        except APIConnectionError as exc:
            raise DeepSeekConnectionError(
                "Could not connect to DeepSeek. Check your network connection and try again."
            ) from exc
        except ConnectionError as exc:
            raise DeepSeekConnectionError(
                "Could not connect to DeepSeek. Check your network connection and try again."
            ) from exc
        except OpenAIError as exc:
            raise DeepSeekConnectionError(
                "DeepSeek could not complete the request. Please try again later."
            ) from exc

        content = _extract_content(response)
        profile_data = _parse_json_object(content)

        try:
            return character_profile_from_dict(profile_data)
        except ValueError as exc:
            raise DeepSeekProfileValidationError(
                "DeepSeek returned a profile that did not match the expected structure."
            ) from exc


def _system_prompt() -> str:
    return (
        "You create structured game character concept profiles. Return only valid JSON. "
        "The JSON must contain exactly these keys: name, role, personality, "
        "short_background, speaking_style, strengths, weaknesses, visual_description, "
        "positive_image_prompt, negative_image_prompt. strengths and weaknesses must be "
        "arrays of concise strings. All other fields must be non-empty strings. Keep the "
        "visual description and positive prompt consistent with the requested game genre, "
        "character role, art style, personality traits, and preferred colors. Do not include "
        "markdown, comments, extra keys, or secrets."
    )


def _user_prompt(character_input: CharacterInput) -> str:
    return (
        "Create one character profile from these inputs:\n"
        f"Character idea: {character_input.idea}\n"
        f"Game genre: {character_input.genre}\n"
        f"Character role: {character_input.role}\n"
        f"Personality traits: {character_input.personality_traits}\n"
        f"Art style: {character_input.art_style}\n"
        f"Preferred colors: {character_input.preferred_colors}\n\n"
        "Return JSON with the required profile fields. The positive image prompt should be "
        "ready for a local image generation workflow. The negative image prompt should list "
        "common image artifacts to avoid."
    )


def _extract_content(response: Any) -> str:
    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as exc:
        raise DeepSeekInvalidJsonError(
            "DeepSeek returned an unreadable response. Please try again."
        ) from exc

    if not isinstance(content, str) or not content.strip():
        raise DeepSeekInvalidJsonError("DeepSeek returned an empty response. Please try again.")

    return content


def _parse_json_object(content: str) -> dict[str, object]:
    try:
        parsed = json.loads(content)
    except JSONDecodeError as exc:
        raise DeepSeekInvalidJsonError(
            "DeepSeek returned invalid JSON. Please try again or use mock mode."
        ) from exc

    if not isinstance(parsed, dict):
        raise DeepSeekInvalidJsonError(
            "DeepSeek returned JSON that was not a profile object. Please try again."
        )

    return parsed

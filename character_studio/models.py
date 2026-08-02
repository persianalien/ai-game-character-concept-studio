from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CharacterInput:
    idea: str
    genre: str
    role: str
    personality_traits: str
    art_style: str
    preferred_colors: str


@dataclass(frozen=True)
class CharacterProfile:
    name: str
    role: str
    personality: str
    short_background: str
    speaking_style: str
    strengths: list[str]
    weaknesses: list[str]
    visual_description: str
    positive_image_prompt: str
    negative_image_prompt: str


PROFILE_FIELD_LABELS = {
    "name": "name",
    "role": "role",
    "personality": "personality",
    "short_background": "short background",
    "speaking_style": "speaking style",
    "strengths": "strengths",
    "weaknesses": "weaknesses",
    "visual_description": "visual description",
    "positive_image_prompt": "positive image prompt",
    "negative_image_prompt": "negative image prompt",
}


def character_profile_from_dict(data: dict[str, object]) -> CharacterProfile:
    missing = [label for field, label in PROFILE_FIELD_LABELS.items() if field not in data]
    if missing:
        raise ValueError(f"Missing profile fields: {', '.join(missing)}.")

    text_fields = [
        "name",
        "role",
        "personality",
        "short_background",
        "speaking_style",
        "visual_description",
        "positive_image_prompt",
        "negative_image_prompt",
    ]
    for field in text_fields:
        value = data[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Profile field '{PROFILE_FIELD_LABELS[field]}' must be text.")

    strengths = _validate_text_list(data["strengths"], "strengths", minimum=2)
    weaknesses = _validate_text_list(data["weaknesses"], "weaknesses", minimum=1)

    return CharacterProfile(
        name=str(data["name"]).strip(),
        role=str(data["role"]).strip(),
        personality=str(data["personality"]).strip(),
        short_background=str(data["short_background"]).strip(),
        speaking_style=str(data["speaking_style"]).strip(),
        strengths=strengths,
        weaknesses=weaknesses,
        visual_description=str(data["visual_description"]).strip(),
        positive_image_prompt=str(data["positive_image_prompt"]).strip(),
        negative_image_prompt=str(data["negative_image_prompt"]).strip(),
    )


def _validate_text_list(value: object, field: str, minimum: int) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"Profile field '{field}' must be a list of text.")

    items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    if len(items) < minimum:
        raise ValueError(f"Profile field '{field}' needs at least {minimum} item(s).")

    return items

from __future__ import annotations

import hashlib
import re

from character_studio.models import CharacterInput, CharacterProfile


class ValidationError(ValueError):
    """Raised when form input is incomplete or not useful enough."""


ADJECTIVES = [
    "Ashen",
    "Bright",
    "Crimson",
    "Hidden",
    "Iron",
    "Lunar",
    "Mistral",
    "Sable",
]

NOUNS = [
    "Aegis",
    "Cipher",
    "Ember",
    "Harbor",
    "Oracle",
    "Sentinel",
    "Vale",
    "Warden",
]

SPEAKING_STYLES = [
    "brief and practical, with flashes of dry humor",
    "formal and mythic, as if reciting old battlefield vows",
    "warm and encouraging, even when the odds look terrible",
    "sharp, suspicious, and full of clipped tactical phrases",
    "poetic and strange, mixing prophecies with street-level slang",
]

STRENGTH_POOL = [
    "Reads danger quickly and adapts under pressure",
    "Inspires allies through visible resolve",
    "Turns limited tools into clever advantages",
    "Understands hidden motives and social tension",
    "Controls space well during tense encounters",
]

WEAKNESS_POOL = [
    "Carries old guilt that can cloud judgment",
    "Distrusts easy victories and slows the group down",
    "Overcommits when someone vulnerable is threatened",
    "Struggles to ask for help before a crisis peaks",
    "Has a reputation that attracts dangerous attention",
]


def create_mock_profile(character_input: CharacterInput) -> CharacterProfile:
    validate_character_input(character_input)

    seed_text = "|".join(
        [
            character_input.idea,
            character_input.genre,
            character_input.role,
            character_input.personality_traits,
            character_input.art_style,
            character_input.preferred_colors,
        ]
    ).lower()
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()

    name = f"{_pick(ADJECTIVES, digest[0])} {_pick(NOUNS, digest[1])}"
    speaking_style = _pick(SPEAKING_STYLES, digest[2])
    strengths = _pick_many(STRENGTH_POOL, digest[3], 3)
    weaknesses = _pick_many(WEAKNESS_POOL, digest[4], 2)

    clean_idea = _clean_sentence(character_input.idea)
    traits = _clean_sentence(character_input.personality_traits)
    colors = _clean_sentence(character_input.preferred_colors)

    visual_description = (
        f"A {character_input.art_style.lower()} {character_input.role.lower()} for a "
        f"{character_input.genre.lower()} game, built around {clean_idea}. The design uses "
        f"{colors} as the main color direction, with costume shapes and props that signal "
        f"{traits}."
    )

    positive_prompt = build_positive_prompt(character_input, name, visual_description)
    negative_prompt = build_negative_prompt()

    return CharacterProfile(
        name=name,
        role=f"{character_input.role} in a {character_input.genre}",
        personality=traits,
        short_background=(
            f"{name} became known after surviving a turning point tied to {clean_idea}. "
            f"Now they move through the world as a {character_input.role.lower()}, balancing "
            "personal history with the needs of the player."
        ),
        speaking_style=speaking_style,
        strengths=strengths,
        weaknesses=weaknesses,
        visual_description=visual_description,
        positive_image_prompt=positive_prompt,
        negative_image_prompt=negative_prompt,
    )


def validate_character_input(character_input: CharacterInput) -> None:
    required_fields = {
        "character idea": character_input.idea,
        "personality traits": character_input.personality_traits,
        "preferred colors": character_input.preferred_colors,
    }

    missing = [label for label, value in required_fields.items() if not value.strip()]
    if missing:
        raise ValidationError(f"Please add {', '.join(missing)} before creating a profile.")

    if len(character_input.idea.strip()) < 12:
        raise ValidationError("Please describe the character idea in at least 12 characters.")


def build_positive_prompt(
    character_input: CharacterInput,
    name: str,
    visual_description: str,
) -> str:
    return (
        f"{name}, full body game character concept art, {character_input.art_style}, "
        f"{character_input.genre}, {character_input.role}, personality traits: "
        f"{_clean_sentence(character_input.personality_traits)}, color palette: "
        f"{_clean_sentence(character_input.preferred_colors)}, {visual_description}, "
        "clear silhouette, readable costume design, detailed face, production-ready character sheet"
    )


def build_negative_prompt() -> str:
    return (
        "low quality, blurry, cropped, extra limbs, duplicate character, unreadable face, "
        "messy silhouette, inconsistent costume, text, watermark, logo, UI elements"
    )


def _pick(options: list[str], seed_byte: int) -> str:
    return options[seed_byte % len(options)]


def _pick_many(options: list[str], seed_byte: int, count: int) -> list[str]:
    start = seed_byte % len(options)
    rotated = options[start:] + options[:start]
    return rotated[:count]


def _clean_sentence(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value.strip())
    return cleaned.rstrip(".")

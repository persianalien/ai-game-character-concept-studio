from __future__ import annotations

import pytest

from character_studio.generator import (
    CharacterInput,
    ValidationError,
    build_negative_prompt,
    create_mock_profile,
)


def sample_input() -> CharacterInput:
    return CharacterInput(
        idea="A retired moon knight who protects a floating market",
        genre="Fantasy RPG",
        role="Mentor",
        personality_traits="brave, dry humor, protective",
        art_style="Painterly Concept Art",
        preferred_colors="silver, teal, midnight blue",
    )


def test_create_mock_profile_is_deterministic() -> None:
    first_profile = create_mock_profile(sample_input())
    second_profile = create_mock_profile(sample_input())

    assert first_profile == second_profile
    assert first_profile.name
    assert len(first_profile.strengths) == 3
    assert len(first_profile.weaknesses) == 2


def test_profile_prompt_uses_user_choices() -> None:
    profile = create_mock_profile(sample_input())

    assert "Fantasy RPG" in profile.positive_image_prompt
    assert "Mentor" in profile.positive_image_prompt
    assert "silver, teal, midnight blue" in profile.positive_image_prompt
    assert "floating market" in profile.visual_description


def test_validation_rejects_missing_required_text() -> None:
    invalid_input = sample_input()
    invalid_input = CharacterInput(
        idea=invalid_input.idea,
        genre=invalid_input.genre,
        role=invalid_input.role,
        personality_traits="",
        art_style=invalid_input.art_style,
        preferred_colors=invalid_input.preferred_colors,
    )

    with pytest.raises(ValidationError, match="personality traits"):
        create_mock_profile(invalid_input)


def test_negative_prompt_blocks_common_artifacts() -> None:
    prompt = build_negative_prompt()

    assert "watermark" in prompt
    assert "extra limbs" in prompt
    assert "UI elements" in prompt

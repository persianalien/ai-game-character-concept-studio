from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from pathlib import Path

import pytest

from character_studio.models import CharacterProfile
from character_studio.storage import (
    CharacterLoadError,
    character_json_bytes,
    list_saved_characters,
    load_character,
    save_character,
)


def sample_profile() -> CharacterProfile:
    return CharacterProfile(
        name="Seren Moonstall",
        role="Mentor in a Fantasy RPG",
        personality="brave, dry humor, protective",
        short_background="A former knight guards a floating market.",
        speaking_style="calm, concise, and edged with dry jokes",
        strengths=["Protects civilians", "Reads magical threats"],
        weaknesses=["Carries old guilt"],
        visual_description="Painterly concept art with silver, teal, and midnight blue armor.",
        positive_image_prompt="Seren Moonstall, Fantasy RPG Mentor, silver and teal armor",
        negative_image_prompt="blurry, watermark, extra limbs",
    )


def sample_metadata() -> dict[str, object]:
    return {
        "seed": 123,
        "width": 512,
        "height": 768,
        "filename": "game_character_seren_00001_.png",
        "prompt_id": "not-saved",
    }


def test_save_character_and_image(tmp_path: Path) -> None:
    saved = save_character(
        profile=sample_profile(),
        profile_source="Mock demo",
        image_metadata=sample_metadata(),
        image_bytes=b"png-bytes",
        base_dir=tmp_path,
    )

    character_dir = tmp_path / saved.character_id
    assert (character_dir / "character.json").exists()
    assert (character_dir / "character.png").read_bytes() == b"png-bytes"
    assert saved.character_id.startswith("seren_moonstall_")


def test_load_saved_character(tmp_path: Path) -> None:
    saved = save_character(
        profile=sample_profile(),
        profile_source="DeepSeek API (deepseek-chat)",
        image_metadata=sample_metadata(),
        image_bytes=b"png-bytes",
        base_dir=tmp_path,
    )

    loaded = load_character(saved.character_id, base_dir=tmp_path)

    assert loaded.profile == sample_profile()
    assert loaded.profile_source == "DeepSeek API (deepseek-chat)"
    assert loaded.image_bytes == b"png-bytes"
    assert loaded.image_metadata == {
        "seed": 123,
        "width": 512,
        "height": 768,
        "filename": "game_character_seren_00001_.png",
    }


def test_character_json_serialization_excludes_unsafe_fields() -> None:
    data = json.loads(
        character_json_bytes(
            profile=sample_profile(),
            profile_source="Mock demo",
            image_metadata=sample_metadata(),
            character_id="seren_moonstall_test",
            saved_at="2026-08-01T00:00:00+00:00",
        ).decode("utf-8")
    )

    assert data["schema_version"] == 1
    assert data["character_id"] == "seren_moonstall_test"
    assert data["profile"] == asdict(sample_profile())
    assert data["image_metadata"] == {
        "seed": 123,
        "width": 512,
        "height": 768,
        "filename": "game_character_seren_00001_.png",
    }
    serialized = json.dumps(data)
    assert "prompt_id" not in serialized
    assert "/Users/" not in serialized
    assert "api_key" not in serialized.lower()


def test_unique_ids_avoid_silent_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = iter(
        [
            uuid.UUID("11111111-0000-0000-0000-000000000001"),
            uuid.UUID("11111111-0000-0000-0000-000000000001"),
            uuid.UUID("22222222-0000-0000-0000-000000000002"),
        ]
    )
    monkeypatch.setattr(uuid, "uuid4", lambda: next(ids))

    first = save_character(
        profile=sample_profile(),
        profile_source="Mock demo",
        image_metadata=sample_metadata(),
        image_bytes=b"first",
        base_dir=tmp_path,
    )
    second = save_character(
        profile=sample_profile(),
        profile_source="Mock demo",
        image_metadata=sample_metadata(),
        image_bytes=b"second",
        base_dir=tmp_path,
    )

    assert first.character_id != second.character_id
    assert (tmp_path / first.character_id / "character.png").read_bytes() == b"first"
    assert (tmp_path / second.character_id / "character.png").read_bytes() == b"second"


def test_invalid_saved_json_is_skipped_and_cannot_load(tmp_path: Path) -> None:
    bad_dir = tmp_path / "bad_character"
    bad_dir.mkdir()
    (bad_dir / "character.json").write_text("{not json", encoding="utf-8")
    (bad_dir / "character.png").write_bytes(b"png")

    assert list_saved_characters(base_dir=tmp_path) == []
    with pytest.raises(CharacterLoadError, match="not valid JSON"):
        load_character("bad_character", base_dir=tmp_path)


def test_missing_image_is_skipped_and_cannot_load(tmp_path: Path) -> None:
    saved = save_character(
        profile=sample_profile(),
        profile_source="Mock demo",
        image_metadata=sample_metadata(),
        image_bytes=b"png",
        base_dir=tmp_path,
    )
    (tmp_path / saved.character_id / "character.png").unlink()

    assert list_saved_characters(base_dir=tmp_path) == []
    with pytest.raises(CharacterLoadError, match="image is missing"):
        load_character(saved.character_id, base_dir=tmp_path)


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CharacterLoadError, match="id is invalid"):
        load_character("../outside", base_dir=tmp_path)

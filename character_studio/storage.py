from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from character_studio.models import CharacterProfile, character_profile_from_dict


SCHEMA_VERSION = 1
DEFAULT_CHARACTERS_DIR = Path("data/characters")


class StorageError(RuntimeError):
    """Base class for safe local storage errors."""


class CharacterSaveError(StorageError):
    pass


class CharacterLoadError(StorageError):
    pass


@dataclass(frozen=True)
class SavedCharacterSummary:
    character_id: str
    name: str
    saved_at: str


@dataclass(frozen=True)
class LoadedCharacter:
    character_id: str
    profile_source: str
    profile: CharacterProfile
    image_metadata: dict[str, int | str]
    image_bytes: bytes
    saved_at: str


def save_character(
    *,
    profile: CharacterProfile,
    profile_source: str,
    image_metadata: dict[str, object],
    image_bytes: bytes,
    base_dir: Path = DEFAULT_CHARACTERS_DIR,
) -> LoadedCharacter:
    profile = character_profile_from_dict(asdict(profile))
    metadata = _validate_image_metadata(image_metadata)
    if not image_bytes:
        raise CharacterSaveError("Cannot save a character without image data.")

    root = _safe_root(base_dir)
    root.mkdir(parents=True, exist_ok=True)
    character_id = _unique_character_id(root, profile.name)
    character_dir = _resolve_character_dir(root, character_id)

    try:
        character_dir.mkdir(parents=False, exist_ok=False)
    except FileExistsError as exc:
        raise CharacterSaveError("A saved character with this id already exists.") from exc

    saved_at = datetime.now(timezone.utc).isoformat()
    payload = _character_payload(
        character_id=character_id,
        saved_at=saved_at,
        profile_source=profile_source,
        profile=profile,
        image_metadata=metadata,
    )

    try:
        (character_dir / "character.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (character_dir / "character.png").write_bytes(image_bytes)
    except OSError as exc:
        raise CharacterSaveError("Could not save the character locally.") from exc

    return LoadedCharacter(
        character_id=character_id,
        profile_source=profile_source,
        profile=profile,
        image_metadata=metadata,
        image_bytes=image_bytes,
        saved_at=saved_at,
    )


def load_character(
    character_id: str,
    *,
    base_dir: Path = DEFAULT_CHARACTERS_DIR,
) -> LoadedCharacter:
    root = _safe_root(base_dir)
    character_dir = _resolve_character_dir(root, character_id)
    json_path = character_dir / "character.json"
    image_path = character_dir / "character.png"

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CharacterLoadError("Saved character data is missing.") from exc
    except json.JSONDecodeError as exc:
        raise CharacterLoadError("Saved character data is not valid JSON.") from exc
    except OSError as exc:
        raise CharacterLoadError("Could not read the saved character.") from exc

    loaded = _loaded_character_from_payload(data, expected_character_id=character_id)

    try:
        image_bytes = image_path.read_bytes()
    except FileNotFoundError as exc:
        raise CharacterLoadError("Saved character image is missing.") from exc
    except OSError as exc:
        raise CharacterLoadError("Could not read the saved character image.") from exc

    if not image_bytes:
        raise CharacterLoadError("Saved character image is empty.")

    return LoadedCharacter(
        character_id=loaded.character_id,
        profile_source=loaded.profile_source,
        profile=loaded.profile,
        image_metadata=loaded.image_metadata,
        image_bytes=image_bytes,
        saved_at=loaded.saved_at,
    )


def list_saved_characters(
    *,
    base_dir: Path = DEFAULT_CHARACTERS_DIR,
) -> list[SavedCharacterSummary]:
    root = _safe_root(base_dir)
    if not root.exists():
        return []

    summaries: list[SavedCharacterSummary] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        try:
            loaded = load_character(child.name, base_dir=root)
        except StorageError:
            continue
        summaries.append(
            SavedCharacterSummary(
                character_id=loaded.character_id,
                name=loaded.profile.name,
                saved_at=loaded.saved_at,
            )
        )

    return sorted(summaries, key=lambda item: item.saved_at, reverse=True)


def character_json_bytes(
    *,
    profile: CharacterProfile,
    profile_source: str,
    image_metadata: dict[str, object],
    character_id: str = "unsaved_character",
    saved_at: str | None = None,
) -> bytes:
    profile = character_profile_from_dict(asdict(profile))
    payload = _character_payload(
        character_id=character_id,
        saved_at=saved_at or datetime.now(timezone.utc).isoformat(),
        profile_source=profile_source,
        profile=profile,
        image_metadata=_validate_image_metadata(image_metadata),
    )
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def sanitize_slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned or "character"


def _unique_character_id(root: Path, character_name: str) -> str:
    for _ in range(10):
        character_id = f"{sanitize_slug(character_name)}_{uuid.uuid4().hex[:8]}"
        character_dir = _resolve_character_dir(root, character_id)
        if not character_dir.exists():
            return character_id
    raise CharacterSaveError("Could not create a unique saved character id.")


def _character_payload(
    *,
    character_id: str,
    saved_at: str,
    profile_source: str,
    profile: CharacterProfile,
    image_metadata: dict[str, int | str],
) -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "character_id": character_id,
        "saved_at": saved_at,
        "profile_source": profile_source,
        "profile": asdict(profile),
        "image_metadata": {
            "seed": image_metadata["seed"],
            "width": image_metadata["width"],
            "height": image_metadata["height"],
            "filename": image_metadata["filename"],
        },
    }


def _loaded_character_from_payload(
    data: object,
    *,
    expected_character_id: str,
) -> LoadedCharacter:
    if not isinstance(data, dict):
        raise CharacterLoadError("Saved character data is incomplete.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise CharacterLoadError("Saved character schema is not supported.")
    if data.get("character_id") != expected_character_id:
        raise CharacterLoadError("Saved character id does not match its folder.")

    saved_at = data.get("saved_at")
    profile_source = data.get("profile_source")
    profile_data = data.get("profile")
    image_metadata = data.get("image_metadata")

    if not isinstance(saved_at, str) or not saved_at.strip():
        raise CharacterLoadError("Saved character date is missing.")
    if not isinstance(profile_source, str) or not profile_source.strip():
        raise CharacterLoadError("Saved character source is missing.")
    if not isinstance(profile_data, dict):
        raise CharacterLoadError("Saved character profile is missing.")

    try:
        profile = character_profile_from_dict(profile_data)
        metadata = _validate_image_metadata(image_metadata)
    except ValueError as exc:
        raise CharacterLoadError("Saved character data is incomplete.") from exc

    return LoadedCharacter(
        character_id=expected_character_id,
        profile_source=profile_source,
        profile=profile,
        image_metadata=metadata,
        image_bytes=b"",
        saved_at=saved_at,
    )


def _validate_image_metadata(value: object) -> dict[str, int | str]:
    if not isinstance(value, dict):
        raise ValueError("Image metadata is missing.")

    seed = value.get("seed")
    width = value.get("width")
    height = value.get("height")
    filename = value.get("filename")

    if not isinstance(seed, int):
        raise ValueError("Image seed is missing.")
    if not isinstance(width, int) or width <= 0:
        raise ValueError("Image width is missing.")
    if not isinstance(height, int) or height <= 0:
        raise ValueError("Image height is missing.")
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("Image filename is missing.")

    return {
        "seed": seed,
        "width": width,
        "height": height,
        "filename": Path(filename).name,
    }


def _safe_root(base_dir: Path) -> Path:
    root = base_dir.resolve()
    return root


def _resolve_character_dir(root: Path, character_id: str) -> Path:
    if character_id != sanitize_slug(character_id):
        raise CharacterLoadError("Saved character id is invalid.")
    character_dir = (root / character_id).resolve()
    if root != character_dir and root not in character_dir.parents:
        raise CharacterLoadError("Saved character path is invalid.")
    return character_dir

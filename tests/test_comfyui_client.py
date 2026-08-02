from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import requests

from character_studio.comfyui_client import (
    ComfyUIClient,
    ComfyUIConnectionError,
    ComfyUIInvalidWorkflowError,
    ComfyUINoOutputImageError,
    ComfyUISettings,
    ComfyUITimeoutError,
    ImageGenerationRequest,
    extract_save_image_metadata,
    load_workflow,
    prepare_workflow,
    safe_filename_prefix,
)


WORKFLOW_PATH = Path("workflows/z_image_character_api.json")


class FakeResponse:
    def __init__(
        self,
        json_data: dict[str, Any] | None = None,
        content: bytes = b"",
        status_code: int = 200,
    ) -> None:
        self._json_data = json_data
        self.content = content
        self.status_code = status_code

    def json(self) -> dict[str, Any]:
        if self._json_data is None:
            raise ValueError("not json")
        return self._json_data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError("request failed")


class FakeSession:
    def __init__(self) -> None:
        self.posts: list[dict[str, Any]] = []
        self.gets: list[dict[str, Any]] = []

    def post(self, url: str, json: dict[str, Any], timeout: float) -> FakeResponse:
        self.posts.append({"url": url, "json": json, "timeout": timeout})
        return FakeResponse({"prompt_id": "prompt-123"})

    def get(
        self,
        url: str,
        timeout: float,
        params: dict[str, str] | None = None,
    ) -> FakeResponse:
        self.gets.append({"url": url, "timeout": timeout, "params": params})
        if url.endswith("/system_stats"):
            return FakeResponse({"system": {}})
        if url.endswith("/history/prompt-123"):
            return FakeResponse(
                {
                    "prompt-123": {
                        "outputs": {
                            "11": {
                                "images": [
                                    {
                                        "filename": "game_character_seren_00001_.png",
                                        "subfolder": "",
                                        "type": "output",
                                    }
                                ]
                            }
                        }
                    }
                }
            )
        if url.endswith("/view"):
            return FakeResponse(content=b"png-bytes")
        return FakeResponse(status_code=404)


class ConnectionFailureSession(FakeSession):
    def get(
        self,
        url: str,
        timeout: float,
        params: dict[str, str] | None = None,
    ) -> FakeResponse:
        raise requests.ConnectionError("raw connection details")


class TimeoutSession(FakeSession):
    def post(self, url: str, json: dict[str, Any], timeout: float) -> FakeResponse:
        raise requests.Timeout("raw timeout details")


class CompletedNoImageSession(FakeSession):
    def get(
        self,
        url: str,
        timeout: float,
        params: dict[str, str] | None = None,
    ) -> FakeResponse:
        self.gets.append({"url": url, "timeout": timeout, "params": params})
        if url.endswith("/history/prompt-123"):
            return FakeResponse({"prompt-123": {"status": {"status_str": "success"}}})
        return FakeResponse({"system": {}})


def test_prepare_workflow_replaces_only_expected_fields_and_preserves_source() -> None:
    source = load_workflow(WORKFLOW_PATH)
    original = copy.deepcopy(source)

    prepared = prepare_workflow(
        source,
        prompt="new prompt",
        seed=42,
        width=768,
        height=512,
        filename_prefix="game_character_test",
    )

    assert source == original
    assert prepared["7"]["inputs"]["text"] == "new prompt"
    assert prepared["4"]["inputs"]["seed"] == 42
    assert prepared["9"]["inputs"]["width"] == 768
    assert prepared["9"]["inputs"]["height"] == 512
    assert prepared["9"]["inputs"]["batch_size"] == 1
    assert prepared["11"]["inputs"]["filename_prefix"] == "game_character_test"
    assert prepared["4"]["inputs"]["steps"] == original["4"]["inputs"]["steps"]
    assert prepared["4"]["inputs"]["sampler_name"] == original["4"]["inputs"]["sampler_name"]


def test_generate_image_submits_prompt_and_downloads_image_without_network() -> None:
    session = FakeSession()
    settings = ComfyUISettings(
        api_url="http://comfy.test",
        request_timeout_seconds=2.0,
        generation_timeout_seconds=5.0,
        poll_interval_seconds=0.0,
    )
    client = ComfyUIClient(settings=settings, session=session)

    result = client.generate_image(
        ImageGenerationRequest(
            prompt="positive prompt",
            seed=123,
            width=512,
            height=768,
            character_name="Seren Moonstall",
        )
    )

    assert result.image_bytes == b"png-bytes"
    assert result.seed == 123
    assert result.filename == "game_character_seren_00001_.png"
    assert result.prompt_id == "prompt-123"
    assert session.posts[0]["url"] == "http://comfy.test/prompt"
    assert session.posts[0]["json"]["prompt"]["7"]["inputs"]["text"] == "positive prompt"
    assert session.gets[-1]["url"] == "http://comfy.test/view"
    assert session.gets[-1]["params"] == {
        "filename": "game_character_seren_00001_.png",
        "subfolder": "",
        "type": "output",
    }


def test_status_check_maps_connection_failure() -> None:
    client = ComfyUIClient(
        settings=ComfyUISettings(api_url="http://comfy.test"),
        session=ConnectionFailureSession(),
    )

    with pytest.raises(ComfyUIConnectionError, match="not running"):
        client.check_status()


def test_prompt_submission_maps_timeout() -> None:
    client = ComfyUIClient(
        settings=ComfyUISettings(api_url="http://comfy.test"),
        session=TimeoutSession(),
    )

    with pytest.raises(ComfyUITimeoutError, match="timed out"):
        client.generate_image(
            ImageGenerationRequest(
                prompt="positive prompt",
                seed=123,
                width=512,
                height=768,
                character_name="Seren",
            )
        )


def test_invalid_workflow_structure_is_rejected() -> None:
    workflow = load_workflow(WORKFLOW_PATH)
    workflow["7"]["class_type"] = "WrongNode"

    with pytest.raises(ComfyUIInvalidWorkflowError, match="node 7"):
        prepare_workflow(
            workflow,
            prompt="prompt",
            seed=1,
            width=512,
            height=768,
            filename_prefix="game_character_test",
        )


def test_missing_output_image_is_rejected() -> None:
    history = {"prompt-123": {"outputs": {"11": {"images": []}}}}

    with pytest.raises(ComfyUINoOutputImageError, match="without returning"):
        extract_save_image_metadata(history, "prompt-123")


def test_completed_generation_without_image_is_rejected() -> None:
    client = ComfyUIClient(
        settings=ComfyUISettings(
            api_url="http://comfy.test",
            poll_interval_seconds=0.0,
        ),
        session=CompletedNoImageSession(),
    )

    with pytest.raises(ComfyUINoOutputImageError, match="without returning"):
        client.generate_image(
            ImageGenerationRequest(
                prompt="positive prompt",
                seed=123,
                width=512,
                height=768,
                character_name="Seren",
            )
        )


def test_safe_filename_prefix_sanitizes_character_name() -> None:
    assert safe_filename_prefix("Seren Moonstall!") == "game_character_seren_moonstall"

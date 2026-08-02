from __future__ import annotations

import copy
import json
import os
import random
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from requests import RequestException, Session


DEFAULT_COMFYUI_API_URL = "http://127.0.0.1:8188"
DEFAULT_WORKFLOW_PATH = Path("workflows/z_image_character_api.json")
MAX_SEED = 2**63 - 1


class ComfyUIError(RuntimeError):
    """Base class for safe ComfyUI user-facing errors."""


class ComfyUIConnectionError(ComfyUIError):
    pass


class ComfyUITimeoutError(ComfyUIError):
    pass


class ComfyUIInvalidWorkflowError(ComfyUIError):
    pass


class ComfyUIPromptRejectedError(ComfyUIError):
    pass


class ComfyUIGenerationError(ComfyUIError):
    pass


class ComfyUINoOutputImageError(ComfyUIError):
    pass


class ComfyUIImageDownloadError(ComfyUIError):
    pass


@dataclass(frozen=True)
class ComfyUISettings:
    api_url: str = DEFAULT_COMFYUI_API_URL
    workflow_path: Path = DEFAULT_WORKFLOW_PATH
    request_timeout_seconds: float = 10.0
    generation_timeout_seconds: float = 180.0
    poll_interval_seconds: float = 1.5

    @classmethod
    def from_env(cls) -> "ComfyUISettings":
        api_url = os.getenv("COMFYUI_API_URL", DEFAULT_COMFYUI_API_URL).strip()
        return cls(api_url=(api_url or DEFAULT_COMFYUI_API_URL).rstrip("/"))


@dataclass(frozen=True)
class ImageGenerationRequest:
    prompt: str
    seed: int | None
    width: int
    height: int
    character_name: str


@dataclass(frozen=True)
class ImageGenerationResult:
    image_bytes: bytes
    seed: int
    width: int
    height: int
    filename: str
    prompt_id: str


class ComfyUIClient:
    def __init__(
        self,
        settings: ComfyUISettings | None = None,
        session: Session | None = None,
    ) -> None:
        self.settings = settings or ComfyUISettings.from_env()
        self._session = session or requests.Session()

    def check_status(self) -> None:
        try:
            response = self._session.get(
                f"{self.settings.api_url}/system_stats",
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
        except requests.Timeout as exc:
            raise ComfyUITimeoutError("ComfyUI status check timed out.") from exc
        except RequestException as exc:
            raise ComfyUIConnectionError(
                "ComfyUI is not running or is unreachable. Start ComfyUI and try again."
            ) from exc

    def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        seed = request.seed if request.seed is not None else random.randint(0, MAX_SEED)
        workflow = prepare_workflow(
            load_workflow(self.settings.workflow_path),
            prompt=request.prompt,
            seed=seed,
            width=request.width,
            height=request.height,
            filename_prefix=safe_filename_prefix(request.character_name),
        )
        client_id = str(uuid.uuid4())
        prompt_id = self._submit_prompt(workflow, client_id)
        image_metadata = self._wait_for_image_metadata(prompt_id)
        image_bytes = self._download_image(image_metadata)

        return ImageGenerationResult(
            image_bytes=image_bytes,
            seed=seed,
            width=request.width,
            height=request.height,
            filename=str(image_metadata["filename"]),
            prompt_id=prompt_id,
        )

    def _submit_prompt(self, workflow: dict[str, Any], client_id: str) -> str:
        try:
            response = self._session.post(
                f"{self.settings.api_url}/prompt",
                json={"prompt": workflow, "client_id": client_id},
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
        except requests.Timeout as exc:
            raise ComfyUITimeoutError("ComfyUI prompt submission timed out.") from exc
        except RequestException as exc:
            raise ComfyUIPromptRejectedError(
                "ComfyUI rejected the image prompt or could not accept the request."
            ) from exc
        except ValueError as exc:
            raise ComfyUIPromptRejectedError("ComfyUI returned an invalid prompt response.") from exc

        prompt_id = data.get("prompt_id") if isinstance(data, dict) else None
        if not isinstance(prompt_id, str) or not prompt_id.strip():
            raise ComfyUIPromptRejectedError("ComfyUI did not return a prompt id.")

        return prompt_id

    def _wait_for_image_metadata(self, prompt_id: str) -> dict[str, str]:
        deadline = time.monotonic() + self.settings.generation_timeout_seconds

        while time.monotonic() < deadline:
            history = self._get_history(prompt_id)
            image_metadata = extract_save_image_metadata(history, prompt_id)
            if image_metadata:
                return image_metadata

            status = _get_prompt_status(history, prompt_id)
            if status in {"error", "failed"}:
                raise ComfyUIGenerationError("ComfyUI generation failed before producing an image.")
            if status in {"success", "completed"}:
                raise ComfyUINoOutputImageError(
                    "ComfyUI finished without returning an output image."
                )

            time.sleep(self.settings.poll_interval_seconds)

        raise ComfyUITimeoutError("ComfyUI image generation timed out.")

    def _get_history(self, prompt_id: str) -> dict[str, Any]:
        try:
            response = self._session.get(
                f"{self.settings.api_url}/history/{prompt_id}",
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
        except requests.Timeout as exc:
            raise ComfyUITimeoutError("ComfyUI history polling timed out.") from exc
        except RequestException as exc:
            raise ComfyUIGenerationError("Could not read ComfyUI generation history.") from exc
        except ValueError as exc:
            raise ComfyUIGenerationError("ComfyUI returned invalid generation history.") from exc

        if not isinstance(data, dict):
            raise ComfyUIGenerationError("ComfyUI returned invalid generation history.")

        return data

    def _download_image(self, image_metadata: dict[str, str]) -> bytes:
        try:
            response = self._session.get(
                f"{self.settings.api_url}/view",
                params={
                    "filename": image_metadata["filename"],
                    "subfolder": image_metadata.get("subfolder", ""),
                    "type": image_metadata.get("type", "output"),
                },
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
        except requests.Timeout as exc:
            raise ComfyUITimeoutError("ComfyUI image download timed out.") from exc
        except RequestException as exc:
            raise ComfyUIImageDownloadError("Could not download the generated image.") from exc

        if not response.content:
            raise ComfyUIImageDownloadError("ComfyUI returned an empty image.")

        return bytes(response.content)


def load_workflow(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError as exc:
        raise ComfyUIInvalidWorkflowError("The ComfyUI workflow file is missing.") from exc
    except json.JSONDecodeError as exc:
        raise ComfyUIInvalidWorkflowError("The ComfyUI workflow file is not valid JSON.") from exc

    if not isinstance(data, dict):
        raise ComfyUIInvalidWorkflowError("The ComfyUI workflow must be a JSON object.")

    validate_workflow(data)
    return data


def prepare_workflow(
    source_workflow: dict[str, Any],
    *,
    prompt: str,
    seed: int,
    width: int,
    height: int,
    filename_prefix: str,
) -> dict[str, Any]:
    validate_workflow(source_workflow)
    workflow = copy.deepcopy(source_workflow)

    workflow["7"]["inputs"]["text"] = prompt
    workflow["4"]["inputs"]["seed"] = seed
    workflow["9"]["inputs"]["width"] = width
    workflow["9"]["inputs"]["height"] = height
    workflow["11"]["inputs"]["filename_prefix"] = filename_prefix

    return workflow


def validate_workflow(workflow: dict[str, Any]) -> None:
    expected_nodes = {
        "7": ("CLIPTextEncode", ["text"]),
        "4": ("KSampler", ["seed"]),
        "9": ("EmptySD3LatentImage", ["width", "height", "batch_size"]),
        "11": ("SaveImage", ["filename_prefix"]),
    }

    for node_id, (class_type, fields) in expected_nodes.items():
        node = workflow.get(node_id)
        if not isinstance(node, dict):
            raise ComfyUIInvalidWorkflowError(f"Workflow is missing node {node_id}.")
        if node.get("class_type") != class_type:
            raise ComfyUIInvalidWorkflowError(
                f"Workflow node {node_id} must be {class_type}."
            )
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            raise ComfyUIInvalidWorkflowError(f"Workflow node {node_id} has invalid inputs.")
        for field in fields:
            if field not in inputs:
                raise ComfyUIInvalidWorkflowError(
                    f"Workflow node {node_id} is missing input '{field}'."
                )

    sampler_inputs = workflow["4"]["inputs"]
    image_inputs = workflow["9"]["inputs"]
    if image_inputs["batch_size"] != 1:
        raise ComfyUIInvalidWorkflowError("Workflow batch_size must be 1.")
    if sampler_inputs.get("steps") != 8:
        raise ComfyUIInvalidWorkflowError("Workflow KSampler steps must remain 8.")
    if sampler_inputs.get("cfg") != 1:
        raise ComfyUIInvalidWorkflowError("Workflow KSampler CFG must remain 1.")
    if sampler_inputs.get("sampler_name") != "euler":
        raise ComfyUIInvalidWorkflowError("Workflow sampler must remain euler.")
    if sampler_inputs.get("scheduler") != "simple":
        raise ComfyUIInvalidWorkflowError("Workflow scheduler must remain simple.")
    if sampler_inputs.get("denoise") != 1:
        raise ComfyUIInvalidWorkflowError("Workflow denoise must remain 1.")


def extract_save_image_metadata(
    history: dict[str, Any],
    prompt_id: str,
) -> dict[str, str] | None:
    prompt_history = history.get(prompt_id)
    if not isinstance(prompt_history, dict):
        return None

    outputs = prompt_history.get("outputs")
    if not isinstance(outputs, dict):
        return None

    save_output = outputs.get("11")
    if not isinstance(save_output, dict):
        return None

    images = save_output.get("images")
    if not isinstance(images, list) or not images:
        raise ComfyUINoOutputImageError("ComfyUI finished without returning an output image.")

    image = images[0]
    if not isinstance(image, dict):
        raise ComfyUINoOutputImageError("ComfyUI returned invalid image metadata.")

    filename = image.get("filename")
    if not isinstance(filename, str) or not filename.strip():
        raise ComfyUINoOutputImageError("ComfyUI returned image metadata without a filename.")

    return {
        "filename": filename,
        "subfolder": str(image.get("subfolder", "")),
        "type": str(image.get("type", "output")),
    }


def safe_filename_prefix(character_name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", character_name.strip().lower()).strip("_")
    return f"game_character_{cleaned or 'character'}"


def _get_prompt_status(history: dict[str, Any], prompt_id: str) -> str | None:
    prompt_history = history.get(prompt_id)
    if not isinstance(prompt_history, dict):
        return None
    status = prompt_history.get("status")
    if not isinstance(status, dict):
        return None
    status_str = status.get("status_str")
    return status_str if isinstance(status_str, str) else None

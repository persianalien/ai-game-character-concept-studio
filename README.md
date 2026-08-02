# AI Game Character Concept Studio

A polished Streamlit portfolio app for designing AI-assisted game character concepts, generating local character art through ComfyUI, and saving completed concepts on disk.

## What It Does

1. Describe a game character.
2. Generate a structured profile with DeepSeek or deterministic Mock mode.
3. Review and edit the image-generation prompt.
4. Generate character art locally through ComfyUI.
5. Regenerate with a new seed, download PNG/JSON, and save/load characters locally.

## Features

- Premium dark Streamlit interface
- DeepSeek API profile generation
- Deterministic local Mock mode
- Editable positive and negative prompts
- Local ComfyUI image generation with Z-Image Turbo workflow
- Seed and resolution controls
- PNG and JSON downloads
- Lightweight filesystem saving/loading
- Unit tests with mocked DeepSeek and ComfyUI calls

Profile generation and image generation are separate actions. Creating or regenerating an image does not call DeepSeek again.

## Demo Screenshots

Place portfolio screenshots in `docs/images/` and reference them here:

```text
docs/images/define-form.png
docs/images/generated-profile.png
docs/images/generated-character.png
```

Example layout:

![Define form](docs/images/define-form.png)

![Generated profile](docs/images/generated-profile.png)

![Generated character](docs/images/generated-character.png)

## Project Structure

```text
.
├── app.py
├── assets/
│   └── styles.css
├── character_studio/
│   ├── comfyui_client.py
│   ├── deepseek_service.py
│   ├── generator.py
│   ├── models.py
│   └── storage.py
├── data/
│   └── characters/
│       └── .gitkeep
├── docs/
│   └── images/
├── tests/
├── workflows/
│   └── z_image_character_api.json
├── .env.example
├── .gitignore
├── README.md
└── requirements.txt
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Run the copy command only once. Running `cp .env.example .env` again after editing will overwrite your saved key.

Edit `.env` and replace the placeholder value:

```bash
DEEPSEEK_API_KEY=your-real-deepseek-api-key
DEEPSEEK_MODEL=deepseek-chat
COMFYUI_API_URL=http://127.0.0.1:8188
```

`DEEPSEEK_MODEL` is optional. The app defaults to `deepseek-chat`.

`COMFYUI_API_URL` is optional. The app defaults to `http://127.0.0.1:8188`.

Mock mode works without a DeepSeek API key.

## ComfyUI Setup

ComfyUI must be running locally before image generation. Verify it in your browser:

```text
http://127.0.0.1:8188
```

Place the tested API workflow at:

```text
workflows/z_image_character_api.json
```

The app only changes the positive prompt, seed, width, height, and filename prefix before submitting the workflow. The Z-Image negative conditioning stays inside the workflow.

## Run The App

```bash
streamlit run app.py
```

In the app, choose `DeepSeek API` for live structured generation or `Mock demo` for deterministic local output without an API key. The displayed result is labeled with its source.

After a profile is visible, use `Generate Character Image` to send the existing positive prompt to ComfyUI. Use `Regenerate with New Seed` to create another image without recreating the profile.

## Saving Characters

After both a profile and generated PNG exist, use `Save Character` to store the current character locally under:

```text
data/characters/<character_id>/
```

Each saved character directory contains:

```text
character.json
character.png
```

The JSON includes the validated profile, profile source, prompts, seed, dimensions, and filename. It does not store API keys, raw API responses, stack traces, or absolute local paths.

Use the `Saved Characters` sidebar section to load a saved character back into the current session. Loading a saved character does not call DeepSeek or ComfyUI. The current character JSON can also be downloaded with `Download Character JSON`; PNG download remains available.

## Run Tests

```bash
pytest
python3 -m py_compile app.py character_studio/*.py tests/*.py
```

Tests use fake clients and do not make real network requests.

## Expected Errors

DeepSeek mode shows safe user-facing messages for:

- Missing `DEEPSEEK_API_KEY`
- Connection failure
- Request timeout
- Invalid JSON
- Profile validation failure

ComfyUI image generation shows safe user-facing messages for:

- ComfyUI not running or unreachable
- Request timeout
- Invalid or incompatible workflow JSON
- Prompt rejection
- Generation failure
- Missing output image
- Image download failure

Raw API responses, secrets, and internal stack traces are not shown in Streamlit.

## GitHub Safety Notes

Do not commit:

- `.env`
- `.venv/`
- `__pycache__/`
- `.pytest_cache/`
- generated files under `data/characters/`

The repository keeps `data/characters/.gitkeep` so the save folder exists, while generated character PNG/JSON files stay local.

## Portfolio Notes

This is a local-first portfolio MVP. DeepSeek and ComfyUI are optional runtime integrations and are not contacted during tests.

## Notes

Never put API keys in source code. Local API settings should live in `.env`.

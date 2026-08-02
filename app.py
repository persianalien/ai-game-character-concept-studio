from __future__ import annotations

import html
from dataclasses import replace
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from character_studio.comfyui_client import (
    ComfyUIClient,
    ComfyUIError,
    ImageGenerationRequest,
)
from character_studio.deepseek_service import (
    DeepSeekError,
    DeepSeekProfileService,
    DeepSeekSettings,
)
from character_studio.generator import CharacterInput, ValidationError, create_mock_profile
from character_studio.storage import (
    CharacterLoadError,
    CharacterSaveError,
    StorageError,
    character_json_bytes,
    list_saved_characters,
    load_character,
    save_character,
)

load_dotenv()

GAME_GENRES = [
    "Fantasy RPG",
    "Sci-Fi Shooter",
    "Cozy Adventure",
    "Horror Survival",
    "Tactical Strategy",
    "Cyberpunk Action",
    "Platformer",
]

CHARACTER_ROLES = [
    "Hero",
    "Companion",
    "Villain",
    "Mentor",
    "Merchant",
    "Boss",
    "NPC Quest Giver",
]

ART_STYLES = [
    "Stylized 3D",
    "Painterly Concept Art",
    "Anime",
    "Dark Fantasy",
    "Pixel Art",
    "Comic Book",
    "Semi-Realistic",
]

RESOLUTIONS = {
    "512 x 768": (512, 768),
    "768 x 512": (768, 512),
}
STREAMLIT_MAX_SAFE_INTEGER = (1 << 53) - 1
STYLE_PATH = Path("assets/styles.css")
POSITIVE_PROMPT_KEY = "editable_positive_prompt"
NEGATIVE_PROMPT_KEY = "editable_negative_prompt"


def load_styles() -> None:
    if STYLE_PATH.exists():
        st.markdown(f"<style>{STYLE_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def escape_html(value: object) -> str:
    return html.escape(str(value), quote=True)


def current_stage() -> str:
    if st.session_state.get("image_bytes") and st.session_state.get("image_metadata"):
        return "Generate"
    if st.session_state.get("profile"):
        return "Develop"
    return "Define"


def render_header() -> None:
    profile_source = st.session_state.get("profile_source", "Not created")
    image_metadata = st.session_state.get("image_metadata")
    local_status = "Image ready" if image_metadata else "Waiting for image"
    st.markdown(
        f"""
        <div class="studio-header">
          <div class="studio-badge">AI CHARACTER PIPELINE</div>
          <div class="studio-title">Character Concept Studio</div>
          <p class="studio-subtitle">
            Shape a character profile with AI, then bring it to life through local generation.
          </p>
          <div class="studio-status-row">
            <span class="studio-meta-pill"><strong>Profile engine</strong> {escape_html(profile_source)}</span>
            <span class="studio-meta-pill"><strong>Image engine</strong> ComfyUI</span>
            <span class="studio-meta-pill"><strong>Local status</strong> {escape_html(local_status)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_stage_indicator()


def render_stage_indicator() -> None:
    active_stage = current_stage()
    stages = ["Define", "Develop", "Generate"]
    stage_markup = []
    for index, stage in enumerate(stages, start=1):
        css_class = "studio-step studio-step-active" if stage == active_stage else "studio-step"
        stage_markup.append(
            f'<span class="{css_class}"><strong>{index}. {stage}</strong></span>'
        )
    st.markdown(
        f'<div class="studio-step-row">{"".join(stage_markup)}</div>',
        unsafe_allow_html=True,
    )


def render_panel_intro(kicker: str, title: str, helper: str) -> None:
    st.markdown(
        f"""
        <div class="studio-panel">
          <div class="studio-section-kicker">{escape_html(kicker)}</div>
          <h2 class="studio-panel-title">{escape_html(title)}</h2>
          <p class="studio-helper">{escape_html(helper)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def set_current_profile(profile: object, source: str) -> None:
    st.session_state["profile"] = profile
    st.session_state["profile_source"] = source
    st.session_state[POSITIVE_PROMPT_KEY] = getattr(profile, "positive_image_prompt")
    st.session_state[NEGATIVE_PROMPT_KEY] = getattr(profile, "negative_image_prompt")


def current_positive_prompt() -> str:
    profile = st.session_state.get("profile")
    fallback = getattr(profile, "positive_image_prompt", "")
    return str(st.session_state.get(POSITIVE_PROMPT_KEY, fallback)).strip() or fallback


def current_negative_prompt() -> str:
    profile = st.session_state.get("profile")
    fallback = getattr(profile, "negative_image_prompt", "")
    return str(st.session_state.get(NEGATIVE_PROMPT_KEY, fallback)).strip() or fallback


def profile_with_current_prompts() -> object:
    profile = st.session_state.get("profile")
    if not profile:
        return profile
    return replace(
        profile,
        positive_image_prompt=current_positive_prompt(),
        negative_image_prompt=current_negative_prompt(),
    )


def render_profile() -> None:
    profile = st.session_state.get("profile")
    if not profile:
        return

    source = st.session_state.get("profile_source", "Unknown")
    st.markdown(
        """
        <div class="studio-panel">
          <div class="studio-section-kicker">Develop</div>
          <h2 class="studio-panel-title">Generated Character Brief</h2>
          <p class="studio-helper">Review the identity, visual direction, and local image output.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    image_col, profile_col = st.columns([1.03, 1], gap="large")
    with image_col:
        render_image_generation()
    with profile_col:
        render_profile_details(profile, source)


def render_profile_details(profile: object, source: str) -> None:
    role = getattr(profile, "role")
    personality = getattr(profile, "personality")
    strengths = getattr(profile, "strengths")
    weaknesses = getattr(profile, "weaknesses")
    st.markdown(
        f"""
        <div class="studio-result-panel">
        <div class="studio-section-kicker">Identity</div>
        <div class="studio-character-name">{escape_html(getattr(profile, "name"))}</div>
        <div class="studio-chip-row">
          <span class="studio-chip studio-chip-gold">{escape_html(role)}</span>
          <span class="studio-chip">{escape_html(personality)}</span>
          <span class="studio-chip">{escape_html(source)}</span>
        </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_profile_text_section("Background", getattr(profile, "short_background"))
    render_profile_text_section("Speaking Style", getattr(profile, "speaking_style"))
    render_chip_section("Strengths", strengths, gold=True)
    render_chip_section("Weaknesses", weaknesses, gold=False)
    render_profile_text_section("Visual Direction", getattr(profile, "visual_description"))
    with st.expander("Generation Prompt", expanded=False):
        if POSITIVE_PROMPT_KEY not in st.session_state:
            st.session_state[POSITIVE_PROMPT_KEY] = getattr(profile, "positive_image_prompt")
        if NEGATIVE_PROMPT_KEY not in st.session_state:
            st.session_state[NEGATIVE_PROMPT_KEY] = getattr(profile, "negative_image_prompt")
        st.text_area("Positive image prompt", height=150, key=POSITIVE_PROMPT_KEY)
        st.text_area("Negative image prompt", height=100, key=NEGATIVE_PROMPT_KEY)


def render_profile_text_section(title: str, body: str) -> None:
    st.markdown(
        f"""
        <div class="studio-profile-section">
          <h4>{escape_html(title)}</h4>
          <p>{escape_html(body)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_chip_section(title: str, items: list[str], gold: bool) -> None:
    chip_class = "studio-chip studio-chip-gold" if gold else "studio-chip"
    chips = "".join(
        f'<span class="{chip_class}">{escape_html(item)}</span>'
        for item in items
    )
    st.markdown(
        f"""
        <div class="studio-profile-section">
          <h4>{escape_html(title)}</h4>
          <div class="studio-chip-row">{chips}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_saved_characters_sidebar() -> None:
    st.sidebar.markdown(
        """
        <div class="studio-sidebar-panel">
          <div class="studio-badge">LOCAL VAULT</div>
          <div class="studio-sidebar-title">Saved Characters</div>
          <p class="studio-sidebar-subtitle">Load a locally saved concept without calling AI or ComfyUI.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    saved_characters = list_saved_characters()
    if not saved_characters:
        st.sidebar.markdown(
            '<div class="studio-empty-copy">No saved characters yet. Save one after generating an image.</div>',
            unsafe_allow_html=True,
        )
        return

    options = {
        f"{item.name} - {item.saved_at[:10]}": item.character_id
        for item in saved_characters
    }
    selected_label = st.sidebar.selectbox("Load saved character", list(options.keys()))
    if st.sidebar.button("Load Character"):
        try:
            saved = load_character(options[selected_label])
            set_current_profile(saved.profile, saved.profile_source)
            st.session_state["image_bytes"] = saved.image_bytes
            st.session_state["image_metadata"] = saved.image_metadata
            st.sidebar.markdown(
                '<div class="studio-compact-success">Saved character loaded.</div>',
                unsafe_allow_html=True,
            )
        except CharacterLoadError as exc:
            st.sidebar.error(str(exc))


def render_image_generation() -> None:
    profile = profile_with_current_prompts()
    if not profile:
        return

    st.markdown(
        """
        <div class="studio-result-panel">
        <div class="studio-section-kicker">Generate</div>
        <h2 class="studio-panel-title">Local Image Output</h2>
        <p class="studio-helper">Generation runs locally through ComfyUI using the current positive prompt.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        st.markdown('<div class="studio-section-kicker">Image Settings</div>', unsafe_allow_html=True)
        settings_cols = st.columns([0.95, 0.7, 1], gap="small")
        with settings_cols[0]:
            resolution_label = st.selectbox("Resolution", list(RESOLUTIONS.keys()))
        with settings_cols[1]:
            random_seed = st.checkbox("Random seed", value=True)
        with settings_cols[2]:
            seed_value = st.number_input(
                "Seed",
                min_value=0,
                max_value=STREAMLIT_MAX_SAFE_INTEGER,
                value=int(st.session_state.get("last_seed_input", 0)),
                step=1,
                disabled=random_seed,
            )

    is_image_generating = bool(st.session_state.get("is_image_generating", False))
    generate_cols = st.columns(2)
    with generate_cols[0]:
        generate_clicked = st.button(
            "Generate Character Image",
            type="primary",
            disabled=is_image_generating,
        )
    with generate_cols[1]:
        regenerate_clicked = st.button(
            "Regenerate with New Seed",
            disabled=is_image_generating,
        )

    if generate_clicked or regenerate_clicked:
        width, height = RESOLUTIONS[resolution_label]
        seed = None if random_seed or regenerate_clicked else int(seed_value)
        st.session_state["last_seed_input"] = int(seed_value)
        generate_character_image(seed=seed, width=width, height=height)

    image_bytes = st.session_state.get("image_bytes")
    image_metadata = st.session_state.get("image_metadata")
    if image_bytes and image_metadata:
        with st.container(border=True):
            st.image(image_bytes, caption=image_metadata["filename"], use_container_width=True)
            st.markdown(
                f"""
                <div class="studio-meta-strip">
                  <span class="studio-meta-pill"><strong>Seed</strong> {escape_html(image_metadata['seed'])}</span>
                  <span class="studio-meta-pill"><strong>Resolution</strong> {escape_html(image_metadata['width'])} x {escape_html(image_metadata['height'])}</span>
                  <span class="studio-meta-pill"><strong>Source</strong> {escape_html(st.session_state.get("profile_source", "Unknown"))}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown('<div class="studio-section-kicker">Downloads</div>', unsafe_allow_html=True)
        st.download_button(
            "Download PNG",
            data=image_bytes,
            file_name=image_metadata["filename"],
            mime="image/png",
        )
        render_character_download_and_save(image_bytes, image_metadata)
    else:
        st.markdown(
            '<div class="studio-image-empty">Generate an image from the current positive prompt when ComfyUI is running.</div>',
            unsafe_allow_html=True,
        )


def render_character_download_and_save(
    image_bytes: bytes,
    image_metadata: dict[str, object],
) -> None:
    profile = st.session_state.get("profile")
    profile_source = st.session_state.get("profile_source", "Unknown")
    if not profile:
        return

    try:
        json_bytes = character_json_bytes(
            profile=profile,
            profile_source=profile_source,
            image_metadata=image_metadata,
        )
        st.download_button(
            "Download Character JSON",
            data=json_bytes,
            file_name="character.json",
            mime="application/json",
        )
    except StorageError as exc:
        st.error(str(exc))
    except ValueError:
        st.error("Cannot prepare character JSON because the current character data is incomplete.")

    if st.button("Save Character"):
        try:
            saved = save_character(
                profile=profile,
                profile_source=profile_source,
                image_metadata=image_metadata,
                image_bytes=image_bytes,
            )
            st.success(f"Character saved: {saved.profile.name}")
        except CharacterSaveError as exc:
            st.error(str(exc))
        except ValueError:
            st.error("Cannot save because the current character data is incomplete.")


def generate_character_image(seed: int | None, width: int, height: int) -> None:
    profile = st.session_state.get("profile")
    if not profile:
        st.error("Create a character profile before generating an image.")
        return

    try:
        st.session_state["is_image_generating"] = True
        with st.spinner("Generating character image with ComfyUI..."):
            client = ComfyUIClient()
            client.check_status()
            result = client.generate_image(
                ImageGenerationRequest(
                    prompt=current_positive_prompt(),
                    seed=seed,
                    width=width,
                    height=height,
                    character_name=profile.name,
                )
            )
        st.session_state["image_bytes"] = result.image_bytes
        st.session_state["image_metadata"] = {
            "seed": result.seed,
            "width": result.width,
            "height": result.height,
            "filename": result.filename,
            "prompt_id": result.prompt_id,
        }
        st.success("Character image generated.")
    except ComfyUIError as exc:
        st.error(str(exc))
    finally:
        st.session_state["is_image_generating"] = False


def main() -> None:
    st.set_page_config(page_title="AI Game Character Concept Studio", layout="wide")
    load_styles()
    render_saved_characters_sidebar()

    render_header()

    is_generating = bool(st.session_state.get("is_generating", False))

    render_panel_intro(
        "Define",
        "Character Input",
        "Set the creative brief, choose a profile engine, and create the structured concept.",
    )
    with st.form("character_form"):
        generation_mode = st.radio(
            "Generation mode",
            ["DeepSeek API", "Mock demo"],
            horizontal=True,
            help="Use mock demo when you want deterministic local output without an API key.",
        )
        idea = st.text_area(
            "Character idea",
            placeholder="Example: A retired moon knight who protects a floating market.",
            height=120,
        )

        cols = st.columns(2)
        with cols[0]:
            genre = st.selectbox("Game genre", GAME_GENRES)
            role = st.selectbox("Character role", CHARACTER_ROLES)
            art_style = st.selectbox("Art style", ART_STYLES)
        with cols[1]:
            personality_traits = st.text_input(
                "Personality traits",
                placeholder="brave, dry humor, protective",
            )
            preferred_colors = st.text_input(
                "Preferred colors",
                placeholder="silver, teal, midnight blue",
            )

        submitted = st.form_submit_button(
            "Create Character Profile",
            type="primary",
            disabled=is_generating,
        )

    if submitted:
        try:
            character_input = CharacterInput(
                idea=idea,
                genre=genre,
                role=role,
                personality_traits=personality_traits,
                art_style=art_style,
                preferred_colors=preferred_colors,
            )
            st.session_state["is_generating"] = True
            with st.spinner("Creating character profile..."):
                if generation_mode == "Mock demo":
                    profile = create_mock_profile(character_input)
                    source = "Mock demo"
                else:
                    settings = DeepSeekSettings.from_env()
                    profile = DeepSeekProfileService(settings).create_profile(character_input)
                    source = f"DeepSeek API ({settings.model})"

            set_current_profile(profile, source)
            st.session_state.pop("image_bytes", None)
            st.session_state.pop("image_metadata", None)
            st.success(f"Character profile created with {source}.")
        except (ValidationError, DeepSeekError) as exc:
            st.session_state.pop("profile", None)
            st.session_state.pop("profile_source", None)
            st.error(str(exc))
        finally:
            st.session_state["is_generating"] = False

    render_profile()


if __name__ == "__main__":
    main()

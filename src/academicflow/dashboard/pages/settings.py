import streamlit as st

from academicflow.dashboard.state import db_session, render_sidebar
from academicflow.processing.agents.contradiction_agent import (
    DEFAULT_SIMILARITY_THRESHOLD,
    SIMILARITY_THRESHOLD_MAX,
    SIMILARITY_THRESHOLD_MIN,
    resolve_contradiction_threshold,
)
from academicflow.processing.skills.gemini import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_TEMPERATURE,
    TEMPERATURE_MAX,
    TEMPERATURE_MIN,
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.storage.repositories import (
    CONTRADICTION_SIMILARITY_THRESHOLD_KEY,
    GEMINI_MODEL_KEY,
    GEMINI_TEMPERATURE_KEY,
    SettingsRepository,
)

render_sidebar()

st.title("Settings")
st.caption("Runtime configuration. Changes take effect on the next pipeline run.")

with db_session() as s:
    current_model = resolve_gemini_model(s)
    current_temperature = resolve_gemini_temperature(s)
    current_threshold = resolve_contradiction_threshold(s)

_MODEL_PRICING: dict[str, tuple[str, str, str]] = {
    "gemini-3.1-flash-lite": ("$0.25", "$1.50", ""),
    "gemini-3-flash": ("$0.50", "$3.00", ""),
    "gemini-3.5-flash": ("$1.50", "$9.00", "includes thinking tokens"),
    "gemini-3.1-pro-preview": (
        "$2.00 / $4.00",
        "$12.00 / $18.00",
        "≤200k / >200k tokens",
    ),
}

st.subheader("AI model")

default_index = (
    AVAILABLE_GEMINI_MODELS.index(current_model)
    if current_model in AVAILABLE_GEMINI_MODELS
    else 0
)
choice = st.selectbox(
    "Gemini model used by triage, extraction, and contradiction skills",
    options=AVAILABLE_GEMINI_MODELS,
    index=default_index,
    help=(
        "Default is gemini-3.1-flash-lite (fastest, cheapest). "
        "Higher models improve quality at proportionally higher cost — "
        "see the pricing line below."
    ),
)
if choice in _MODEL_PRICING:
    inp, out, note = _MODEL_PRICING[choice]
    pricing_line = (
        f"Standard pricing: {inp.replace('$', r'\$')} / 1M input"
        f" · {out.replace('$', r'\$')} / 1M output"
    )
    if note:
        pricing_line += f" · {note}"
    st.caption(pricing_line)

st.markdown(f"**Current model:** `{current_model}`")
if current_model not in AVAILABLE_GEMINI_MODELS:
    st.info(
        f"`{current_model}` is set via env/override and not in the dropdown — "
        "saving below will switch the system to the selected dropdown value."
    )

st.subheader("Sampling temperature")
temperature_choice = st.number_input(
    "Temperature applied to every Gemini skill call",
    min_value=TEMPERATURE_MIN,
    max_value=TEMPERATURE_MAX,
    value=float(current_temperature),
    step=0.1,
    format="%.2f",
    help=(
        f"Default is {DEFAULT_TEMPERATURE:.1f} (greedy decoding). Re-runs "
        "of theme extraction, matrix synthesis, and the Review Builder are "
        "deterministic at 0.0 — raise it only when you want the model to "
        "produce more varied drafts on regeneration."
    ),
)
st.markdown(f"**Current temperature:** `{current_temperature:.2f}`")

st.subheader("Contradiction detection")
threshold_choice = st.slider(
    "Cosine similarity threshold for contradiction candidates",
    min_value=SIMILARITY_THRESHOLD_MIN,
    max_value=SIMILARITY_THRESHOLD_MAX,
    value=float(current_threshold),
    step=0.01,
    format="%.2f",
    help=(
        f"Default is {DEFAULT_SIMILARITY_THRESHOLD:.2f}. Only finding pairs "
        "above this cosine similarity are sent to Gemini for arbitration. "
        "Lowering the value surfaces more candidates and proportionally "
        "more Gemini calls per run — roughly doubling the candidate count "
        "for every 0.05 you drop."
    ),
)
st.markdown(f"**Current threshold:** `{current_threshold:.2f}`")

if st.button("Save", type="primary"):
    with db_session() as s:
        repo = SettingsRepository(s)
        repo.set(GEMINI_MODEL_KEY, choice)
        repo.set(GEMINI_TEMPERATURE_KEY, f"{float(temperature_choice):.2f}")
        repo.set(
            CONTRADICTION_SIMILARITY_THRESHOLD_KEY,
            f"{float(threshold_choice):.2f}",
        )
    st.cache_data.clear()
    st.success(
        f"Saved. Next run will use `{choice}` at temperature "
        f"`{float(temperature_choice):.2f}` with contradiction threshold "
        f"`{float(threshold_choice):.2f}`."
    )
    st.toast("Settings saved", icon="✅")

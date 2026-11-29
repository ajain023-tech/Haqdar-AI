import unicodedata

import pytest

from backend.api.schemas import Profile
from backend.core import states as st
from backend.core.states import STATES, canonical_state, find_state
from backend.rules.engine import evaluate_one
from backend.rules.profile import extract_profile
from ingest.criteria import normalise


def test_canonical_list_is_28_states_plus_8_uts_and_shared():
    import scripts.load_hf_dataset as loader
    assert len(STATES) == len(set(STATES)) == 36
    assert loader.STATES is STATES  # one list: spellings can't drift between loader and extractor


@pytest.mark.parametrize("state", STATES)
def test_every_canonical_state_resolves(state):
    assert canonical_state(state) == state
    assert canonical_state(state.lower()) == state
    assert find_state(f"I live in {state} with my family") == state


@pytest.mark.parametrize("state", STATES)
def test_every_state_has_a_hindi_name_that_resolves(state):
    hindi = [a for a, s in st.ALIASES.items() if s == state and any("ऀ" <= ch <= "ॿ" for ch in a)]
    assert hindi, f"no Hindi name for {state}"
    for name in hindi:
        assert find_state(f"मैं {name} से हूँ") == state


@pytest.mark.parametrize("text,state", [
    ("main J&K se hoon", "Jammu And Kashmir"),
    ("Jammu & Kashmir", "Jammu And Kashmir"),
    ("jammu and kashmir", "Jammu And Kashmir"),
    ("I am from Pondicherry", "Puducherry"),
    ("Orissa ka kisan", "Odisha"),
    ("UP se hoon", "Uttar Pradesh"),
    ("MP mein rehta hoon", "Madhya Pradesh"),
    ("HP ka seb kisan", "Himachal Pradesh"),
    ("TN student", "Tamil Nadu"),
    ("WB labourer", "West Bengal"),
    ("AP farmer 2 acres", "Andhra Pradesh"),
    ("from U.P.", "Uttar Pradesh"),
    ("Dadra and Nagar Haveli", "Dadra And Nagar Haveli And Daman And Diu"),
    ("Andaman & Nicobar", "Andaman And Nicobar Islands"),
    ("new delhi", "Delhi"),
    ("मैं यूपी से हूँ", "Uttar Pradesh"),
])
def test_variants_and_short_codes(text, state):
    assert find_state(text) == state


@pytest.mark.parametrize("text", [
    "I want to set up a shop", "Stand-Up India loan", "STAND-UP INDIA", "please help", "hp", "up", "mp",
    "tn wb ap", "Bengal gram crop", "मैं असमर्थ हूँ", "MP3 player", "",
])
def test_no_false_state_matches(text):
    assert find_state(text) is None


def test_nukta_forms_match_either_way():
    decomposed = unicodedata.normalize("NFD", "उड़ीसा")
    assert find_state(f"{decomposed} से") == "Odisha"


def test_first_state_mentioned_wins():
    assert find_state("Bihar se hoon, ab Delhi mein kaam") == "Bihar"


def test_whole_value_accepts_codes_in_any_case_and_rejects_unknown():
    assert canonical_state("up") == "Uttar Pradesh"
    assert canonical_state("j&k") == "Jammu And Kashmir"
    assert canonical_state("ALL") is None and canonical_state("Atlantis") is None


def test_profile_schema_canonicalises_state():
    assert Profile(state="orissa").state == "Odisha"
    assert Profile(state="J&K").state == "Jammu And Kashmir"
    assert Profile(state="Atlantis").state == "Atlantis"  # unknown kept, not dropped


def test_extractor_returns_canonical_state():
    assert extract_profile("main jammu & kashmir ka kisan hoon")["state"] == "Jammu And Kashmir"


def test_engine_guard_variant_spelling_does_not_turn_into_no():
    scheme = {"id": 1, "slug": "jk", "name": "JK scheme", "criteria": {"states": ["Jammu and Kashmir"]}}
    for spelling in ("J&K", "Jammu & Kashmir", "jammu and kashmir", "Jammu And Kashmir"):
        assert evaluate_one({"state": spelling}, scheme).verdict == "eligible"
    assert evaluate_one({"state": "Bihar"}, scheme).verdict == "no"


def test_criteria_normalise_canonicalises_llm_states():
    assert normalise({"states": ["Orissa", "J&K"]}, "ALL")["states"] == ["Odisha", "Jammu And Kashmir"]
    assert normalise({"states": ["all"]}, "ALL")["states"] == ["ALL"]


# Labels exactly as myScheme's search facet writes them (beneficiaryState), Nov 2026.
@pytest.mark.parametrize("label,state", [
    ("Dadra & Nagar Haveli and Daman & Diu", "Dadra And Nagar Haveli And Daman And Diu"),
    ("Jammu and Kashmir", "Jammu And Kashmir"),
    ("Andaman and Nicobar Islands", "Andaman And Nicobar Islands"),
    ("All", None),
])
def test_myscheme_facet_labels(label, state):
    assert canonical_state(label) == state


def test_ampersand_spacing_variants():
    for text in ("J&K", "J & K", "j &k", "Jammu &Kashmir"):
        assert find_state(f"from {text}") == "Jammu And Kashmir"

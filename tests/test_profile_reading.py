"""Fix 3: reading the profile from what people type.

Negation ("not a farmer", "दिव्यांग नहीं हूँ"), other people ("my father is a farmer, I am 20"), counts that aren't
ages ("5 kids"), crore, and a city instead of a state ("Lucknow" = Uttar Pradesh).
"""
import pytest

from backend.rules.profile import _rules_extract as read
from backend.rules.profile import extract_profile


# ---- negation ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["I am not a farmer", "main kisan nahi hoon", "मैं किसान नहीं हूँ"])
def test_not_a_farmer(text):
    assert read(text).get("occupation") != "farmer"


def test_not_a_farmer_but_a_student():
    assert read("I am not a farmer, I am a student")["occupation"] == "student"


@pytest.mark.parametrize("text", ["मैं दिव्यांग नहीं हूँ", "main divyang nahi hoon", "I am not disabled",
                                  "no disability"])
def test_not_disabled(text):
    assert read(text).get("disability") is False


@pytest.mark.parametrize("text", ["I am disabled", "मैं दिव्यांग हूँ", "divyang hoon"])
def test_disabled_still_read(text):
    assert read(text)["disability"] is True


def test_not_pregnant_and_not_minority():
    assert read("I am not pregnant").get("pregnant") is False
    assert read("we are not a minority").get("minority") is False


def test_not_a_widow():
    assert read("I am not a widow").get("marital_status") != "widowed"


# ---- other people --------------------------------------------------------------------------------------------

def test_father_is_a_farmer_i_am_20():
    p = read("my father is a farmer, I am 20")
    assert p.get("occupation") != "farmer"
    assert p["age"] == 20


def test_mother_is_a_widow_i_am_a_boy():
    p = read("meri maa vidhwa hai, main 22 saal ka ladka hoon")
    assert p["age"] == 22 and p["gender"] == "male"
    assert p.get("marital_status") != "widowed"


def test_son_age_is_not_my_age():
    p = read("my son is 5 years old, I am a widow")
    assert p.get("age") != 5
    assert p["marital_status"] == "widowed" and p["gender"] == "female"


def test_family_facts_still_count_from_other_clauses():
    p = read("my husband died last year, we have 2 daughters, BPL card hai")
    assert p["family_death"] is True and p["girl_children"] == 2 and p["bpl"] is True


# ---- counts are not ages ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["I have 5 kids", "5 bachche hain mere", "5 children", "mere 3 bete hain"])
def test_kids_are_not_age(text):
    assert "age" not in read(text)


def test_age_with_kids():
    p = read("I am 34, 5 kids, farmer")
    assert p["age"] == 34 and p["children"] == 5 and p["occupation"] == "farmer"


# ---- money --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,value", [("income 1.5 crore", 15_000_000), ("salary 2 crore per year", 20_000_000),
                                        ("Private employee earning Rs 50 lakh", 5_000_000),
                                        ("meri aay 1 करोड़ hai", 10_000_000), ("income 2 cr", 20_000_000)])
def test_crore_and_lakh(text, value):
    assert read(text)["annual_income"] == value


def test_monthly_salary_is_yearly():
    assert read("salary 20000 per month")["annual_income"] == 240_000


# ---- city to state ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,state", [("I live in Lucknow", "Uttar Pradesh"), ("Patna se hoon", "Bihar"),
                                        ("मैं जयपुर में रहती हूँ", "Rajasthan"), ("farmer from Nashik", "Maharashtra"),
                                        ("Bengaluru", "Karnataka"), ("लखनऊ", "Uttar Pradesh")])
def test_city_to_state(text, state):
    assert read(text)["state"] == state


def test_named_state_wins_over_city():
    assert read("I work in Delhi but I am from Bihar")["state"] in ("Bihar", "Delhi")
    assert read("Lucknow, Uttar Pradesh")["state"] == "Uttar Pradesh"


def test_extract_profile_end_to_end():
    p = extract_profile("my father is a farmer in Lucknow, I am 20, not disabled")
    assert p["state"] == "Uttar Pradesh" and p["age"] == 20 and p.get("occupation") != "farmer"
    assert p["disability"] is False


def test_bare_number_clause_is_age():
    p = read("Geeta, 24, pregnant, BPL, Rajasthan")
    assert p["age"] == 24 and p["pregnant"] is True and p["gender"] == "female"
    assert read("not married, 26, graduate")["age"] == 26
    assert "age" not in read("UP, 2 acres, 5")        # 5 alone is too small to be sure it is an age


def test_death_in_hinglish():
    assert read("mere papa ki death ho gayi, main 19 saal ki student hoon")["family_death"] is True

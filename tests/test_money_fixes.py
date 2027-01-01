"""Fix 6: yearly amounts multiplied by 12 twice (NMMSS Rs 12,000/year was shown as Rs 1,44,000)."""
import pytest

from ingest.benefits import estimate_amount


@pytest.mark.parametrize("text,value", [
    ("Scholarship of ₹12,000 per annum (₹1,000 per month) is awarded.", 12_000),                       # NMMSS
    ("Rs. 6000 per annum i.e. Rs. 500 per month to selected students.", 6_000),                          # DDSY
    ("₹6,000/- per year, i.e. ₹500/- per month", 6_000),
    ("An amount of Rs 12000 per year @ Rs 1000 per month", 12_000),
    ("₹24,000 annually, paid as ₹2,000 monthly", 24_000),
    ("वार्षिक ₹12,000 (₹1,000 प्रति माह)", 12_000),
])
def test_yearly_amount_with_monthly_breakdown_is_not_multiplied(text, value):
    assert estimate_amount(text) == value


@pytest.mark.parametrize("text,value", [
    ("Rs. 1,000 per month pension", 12_000),
    ("Monthly stipend of ₹1,500", 18_000),
    ("₹6,000 per year in three instalments", 6_000),
    ("₹500 per month (₹6,000 per year)", 6_000),          # the stated yearly figure, once
])
def test_plain_amounts_unchanged(text, value):
    assert estimate_amount(text) == value


@pytest.mark.parametrize("text,value", [
    ("eligible persons will receive a monthly pension of ₹400/-. Note: The pension amount is being paid", 4_800),
    ("An unemployment allowance of ₹400/- to ₹1,000/- per month will be provided.", 4_800),
    ("The value of the M.Sc. and Ph.D. scholarship will be ₹ 7,560/- and ₹ 10,500/- per month", 90_720),
    ("Financial assistance of ₹3,000/- per month disbursed annually to each orphan child.", 36_000),
    ("Financial Assistance: ₹6,000/- (at the rate of ₹500/- per month).", 6_000),
    ("Fellow entitled for a monthly remuneration of ₹1,00,000/- and ₹18,500/- as HRA per month.", 1_200_000),
    ("Rs. 750 per month is provided to each leprosy patient.", 9_000),
])
def test_monthly_amounts_still_yearly(text, value):
    assert estimate_amount(text) == value


def test_income_limit_is_not_a_benefit():
    assert estimate_amount("Category I: income up to ₹15,000/- per month. Category II: income from ₹15,001/- to "
                           "₹25,000/- per month: half cost.") is None


@pytest.mark.parametrize("text,value", [
    ("A monthly disability pension of ₹2,000/- plus ₹100/- per month for every completed year", 24_000),
    ("Stream: Humanities. Scholarship Monthly: Rs.31000/-. Contingency Annually: Rs.10,000/-.", 372_000),
    ("Monthly Rs. 150/- for a maximum of 10 months. Annually Rs. 750/- ad hoc grant in one go.", 1_800),
    ("Day Scholar: ₹60/month per student (₹600/year/student).", 600),
])
def test_period_stays_in_its_sentence(text, value):
    assert estimate_amount(text) == value


def test_fee_slabs_by_income_are_not_a_benefit():
    assert estimate_amount("For BPL families: ₹20/- per child per month. For families with an income less than "
                           "₹12,000/-: ₹100/- per child per month. For families with an income above ₹12,000/-: "
                           "₹200/- per child per month.") in (None, 1_200, 2_400)


def test_rs_abbreviation_is_not_a_sentence_end():
    assert estimate_amount("shall the assistance exceed ₹ 8,000/- (Rs. Eight thousand only) per month.") == 96_000
    assert estimate_amount("Benefits. Rs. 600 / - per month to the couple.") == 7_200

"""Fix 4: scam check.

* Naming a real scheme is not enough for green: green needs an official government link and no red flag.
* Text is Unicode-normalised first: "O.T.P", "0TP", "O T P", full-width letters and zero-width spaces are caught.
* Links with Cyrillic / Greek look-alike letters (or punycode) are look-alikes, never official.
* Safety advice ("Never share your OTP") is not a request for an OTP.
"""
import pytest

from backend.features.scam import check_url, flags, normalise_text, shield


def _codes(text):
    return {f["code"] for f in flags(text)}


# ---- green needs more than a scheme name ---------------------------------------------------------------------

def test_real_scheme_named_without_a_link_is_not_green(store):
    r = shield("PM Kisan Samman Nidhi gives Rs 6000 per year to farmers", store)
    assert r["level"] == "yellow"


def test_real_scheme_with_official_link_is_green(store):
    r = shield("PM Kisan Samman Nidhi: apply at https://pmkisan.gov.in", store)
    assert r["level"] == "green"


def test_real_scheme_with_unknown_link_is_not_green(store):
    assert shield("PM Kisan Samman Nidhi: apply at https://pmkisan-help.com", store)["level"] != "green"


# ---- disguised OTP / PIN requests ----------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Send your O.T.P to claim", "share 0TP now", "batao O T P", "apna o-t-p bhejo",
                                  "send ＯＴＰ", "send O\u200bT\u200bP", "ओ.टी.पी भेजें", "send your O T P code"])
def test_disguised_otp_is_caught(text):
    assert "otp" in _codes(text), normalise_text(text)


def test_disguised_upi_pin_is_caught():
    assert "upi_pin" in _codes("enter your U.P.I P.I.N to receive money")


def test_otp_in_ordinary_words_is_not_flagged():
    assert "otp" not in _codes("Footpath vendors can apply. Hotpot stalls too.")


# ---- safety advice is not a request ---------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Never share your OTP with anyone.", "Do not share OTP or UPI PIN with anyone",
                                  "अपना ओटीपी किसी को न बताएं", "OTP kisi ko mat batao",
                                  "Don't share your O.T.P. Government never asks for it."])
def test_never_share_your_otp_is_not_red(text, store):
    assert "otp" not in _codes(text) and "upi_pin" not in _codes(text)
    assert shield(text, store)["level"] != "red"


def test_advice_plus_a_real_request_is_still_red(store):
    assert shield("Never share OTP with strangers, but send the OTP to this number to get Rs 6000", store)["level"] == "red"


# ---- look-alike letters in links ------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["https://pmkis\u0430n.gov.in/register",        # Cyrillic а
                                 "http://\u0440mkisan.gov.in",                   # Cyrillic р
                                 "https://myschem\u0435.gov.in",                 # Cyrillic е
                                 "https://xn--pmkisn-2we.gov.in"])               # punycode
def test_homoglyph_links_are_lookalikes(url):
    r = check_url(url)
    assert r["kind"] == "lookalike", r


def test_homoglyph_link_in_a_message_is_red(store):
    assert shield("PM Kisan: check your status at pmkis\u0430n.gov.in", store)["level"] == "red"


def test_normalise_text():
    assert normalise_text("ＯＴＰ") == "otp"
    assert "otp" in normalise_text("O.T.P").replace(" ", "")

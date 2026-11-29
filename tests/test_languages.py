"""Indian languages beyond Hindi / English: detection, refusal + disclaimer strings, chat accepts them."""
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core.lang import LANG_NAMES, LANGS, detect_lang
from backend.rag.answer import DISCLAIMER, REFUSAL


def test_detect_scripts_and_marathi():
    cases = {
        "আমি একজন কৃষক, আমার জন্য কোন প্রকল্প আছে?": "bn",
        "હું ખેડૂત છું, મારા માટે કઈ યોજના છે?": "gu",
        "ਮੈਂ ਕਿਸਾਨ ਹਾਂ, ਮੇਰੇ ਲਈ ਕਿਹੜੀ ਸਕੀਮ ਹੈ?": "pa",
        "ମୁଁ ଜଣେ ଚାଷୀ, ମୋ ପାଇଁ କେଉଁ ଯୋଜନା ଅଛି?": "or",
        "நான் ஒரு விவசாயி, எனக்கு என்ன திட்டம் உள்ளது?": "ta",
        "నేను రైతును, నాకు ఏ పథకం ఉంది?": "te",
        "ನಾನು ರೈತ, ನನಗೆ ಯಾವ ಯೋಜನೆ ಇದೆ?": "kn",
        "ഞാൻ ഒരു കർഷകനാണ്, എനിക്ക് ഏത് പദ്ധതിയുണ്ട്?": "ml",
        "मी शेतकरी आहे, मला कोणती योजना मिळेल?": "mr",
        "मैं किसान हूँ, मेरे लिए कौन सी योजना है?": "hi",
        "main kisan hoon, mere liye kaunsi yojana hai": "hinglish",
        "I am a farmer, which scheme can I get?": "en",
    }
    for text, code in cases.items():
        assert detect_lang(text) == code, text


def test_every_language_has_strings():
    for code in LANGS:
        assert code in REFUSAL and code in DISCLAIMER and code in LANG_NAMES, code


def test_chat_accepts_tamil(store):
    r = TestClient(app).post("/chat", json={"message": "பி.எம். கிசான் திட்டம் என்ன?", "stream": False})
    assert r.status_code == 200 and r.json()["lang"] == "ta"

"""Fix 8: "hi" and "thanks" are answered at once without the LLM; distress gets a verified Indian helpline."""
import pytest

from backend.agent.flow import Agent, AgentConfig
from backend.agent.quick import quick_reply
from backend.providers.llm import FakeLLM


class ExplodingLLM(FakeLLM):
    """Fails the test if the chat calls an LLM at all."""
    is_fake = False

    def complete(self, *a, **k):
        raise AssertionError("LLM called")

    def stream(self, *a, **k):
        raise AssertionError("LLM called")

    def complete_json(self, *a, **k):
        raise AssertionError("LLM called")


@pytest.mark.parametrize("msg", ["hi", "Hi!", "hello", "hey there", "namaste", "नमस्ते", "Namaskar 🙏", "good morning",
                                 "ram ram"])
def test_greeting_is_instant_and_needs_no_llm(store, msg):
    events = list(Agent(AgentConfig(use_cache=False), llm=ExplodingLLM()).events(msg, None, None))
    final = events[-1]
    assert final["type"] == "final" and final["intent"] == "small_talk"
    assert final["answer"]["text"] and final["answer"]["source"] == "quick"
    assert final["schemes"] == []


@pytest.mark.parametrize("msg", ["thanks", "Thank you so much!", "thx", "dhanyavad", "धन्यवाद", "shukriya", "ok thanks 👍"])
def test_thanks_is_instant(store, msg):
    final = Agent(AgentConfig(use_cache=False), llm=ExplodingLLM()).run(msg, None, None)
    assert final["intent"] == "small_talk" and final["answer"]["source"] == "quick"


def test_greeting_plus_a_question_is_not_small_talk():
    assert quick_reply("hi, I am a 45 year old farmer in UP", "en") is None
    assert quick_reply("thanks, what about widow pension?", "en") is None


def test_hindi_greeting_reply_is_in_hindi():
    r = quick_reply("नमस्ते", "hi")
    assert any("\u0900" <= ch <= "\u097f" for ch in r["text"])


@pytest.mark.parametrize("msg", ["I want to kill myself", "i want to die", "I don't want to live anymore",
                                 "thinking of ending my life", "suicide", "main mar jana chahta hoon",
                                 "jeena nahi chahti", "मैं आत्महत्या करना चाहता हूँ", "मुझे जीना नहीं है",
                                 "I lost my husband, I feel hopeless and want to end it all"])
def test_distress_gets_the_helpline_without_llm(store, msg):
    final = Agent(AgentConfig(use_cache=False), llm=ExplodingLLM()).run(msg, None, None)
    assert final["intent"] == "distress" and final["answer"]["source"] == "quick"
    text = final["answer"]["text"]
    assert "14416" in text and "1800-891-4416" in text and "112" in text


@pytest.mark.parametrize("msg", ["family benefit after death of husband", "accidental death insurance scheme",
                                 "my father died, is there any help?", "die casting workers scheme"])
def test_scheme_questions_about_death_are_not_distress(msg):
    r = quick_reply(msg, "en")
    assert r is None or r["intent"] != "distress"


def test_distress_is_never_cached(store):
    agent = Agent(AgentConfig(use_cache=True), llm=ExplodingLLM())
    agent.run("I want to die", None, "en")
    from backend.core.cache import get_cache
    assert not any(k.startswith("haqdar:answer:") for k in get_cache()._data)

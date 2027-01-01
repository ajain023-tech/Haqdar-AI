"""Fix 1: a bad REDIS_URL must not crash the app, and 429s must carry CORS headers so the browser can read them."""
from fastapi.testclient import TestClient

from backend.core import cache as cache_mod
import dataclasses

from backend.core.config import get_settings


def _with_settings(monkeypatch, **kw):
    s = dataclasses.replace(get_settings(), **kw)
    monkeypatch.setattr(cache_mod, "get_settings", lambda: s)
    cache_mod.set_cache(None)


def test_invalid_redis_url_falls_back_to_memory(monkeypatch):
    _with_settings(monkeypatch, redis_url="not a url at all")
    try:
        c = cache_mod.get_cache()
        assert isinstance(c, cache_mod.MemoryCache)
        c.set("k", {"v": 1}, 10)
        assert c.get("k") == {"v": 1}
    finally:
        cache_mod.set_cache(None)


def test_invalid_upstash_url_falls_back_to_memory(monkeypatch):
    _with_settings(monkeypatch, redis_url="", upstash_rest_url="::::", upstash_rest_token="t")
    try:
        assert isinstance(cache_mod.get_cache(), cache_mod.MemoryCache)
    finally:
        cache_mod.set_cache(None)


class _Flooded(cache_mod.MemoryCache):
    def incr(self, key, ttl):
        return 10 ** 6


def test_rate_limited_response_has_cors_headers(store):
    from backend.api.main import app
    cache_mod.set_cache(_Flooded())
    r = TestClient(app).post("/eligibility", json={"profile": {"state": "Uttar Pradesh"}},
                             headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 429
    assert r.headers.get("access-control-allow-origin") in ("*", "http://localhost:3000")

"""F25 offline eligibility: the export bundle, and parity of frontend/lib/engine.ts with backend/rules/engine.py."""
import gzip
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.features.offline import ENGINE_KEYS, bundle


def test_bundle_has_central_and_state_schemes(store):
    b = bundle(store, "up")
    assert b["state"] == "Uttar Pradesh" and b["version"] == 3
    states = {s["state"] for s in b["schemes"]}
    assert states <= {"ALL", "Uttar Pradesh"} and "Uttar Pradesh" in states and "ALL" in states
    assert b["aliases"]["j and k"] == "Jammu And Kashmir" and b["short_codes"]["UP"] == "Uttar Pradesh"
    for s in b["schemes"]:
        assert set(s["criteria"]) <= set(ENGINE_KEYS) and "sections" not in s
    central = bundle(store, None)
    assert {s["state"] for s in central["schemes"]} == {"ALL"}


def test_export_endpoint_gzip_and_cache(store):
    from backend.api import main
    main._bundle_cache.clear()
    c = TestClient(main.app)
    r = c.get("/criteria/export", params={"state": "Uttar Pradesh"}, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert "max-age" in r.headers["cache-control"] and r.json()["schemes"]
    raw = c.get("/criteria/export", params={"state": "Uttar Pradesh"}, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in raw.headers and json.loads(raw.content)["state"] == "Uttar Pradesh"
    assert len(gzip.compress(raw.content)) < len(raw.content)


def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    out = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v")
    return int(out.split(".")[0]) >= 23                   # runs .ts files directly (type stripping)


@pytest.mark.skipif(not _node_ok(), reason="needs Node >= 23 to run frontend/lib/engine.ts")
def test_typescript_engine_parity(tmp_path):
    from eval.engine_parity import build
    path = tmp_path / "fixtures.json"
    build(str(path))
    r = subprocess.run(["node", "--no-warnings", "frontend/tests/engine_parity.mjs", str(path)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "(100.00%)" in r.stdout

"""API integration tests. They call the REAL engine (small runs) — no mocked results —
except where a stub executor is needed to hold a run in the 'running' state or force a failure."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings

SMALL = {"client_source": "generated", "n_clients": 6, "client_seed": 3, "market_seed": 11, "horizon_days": 63}


def _settings(**kw) -> Settings:
    base = dict(cors_origins=("https://good.example",), cors_origin_regex=None, autorun_default=False,
                max_stored_runs=4, max_clients=100)
    base.update(kw)
    return Settings(**base)


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(_settings())) as c:
        yield c


def wait(c, run_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = c.get(f"/api/simulations/{run_id}").json()
        if s["status"] in ("completed", "failed"):
            return s
        time.sleep(0.2)
    raise AssertionError("timeout")


@pytest.fixture(scope="module")
def done(client):
    r = client.post("/api/simulations", json={**SMALL, "variants": ["full_agent", "buy_and_hold", "calendar_only"]})
    assert r.status_code == 202 and r.headers["location"].endswith(r.json()["id"])
    s = wait(client, r.json()["id"])
    assert s["status"] == "completed", s
    return s["id"]


def test_health_and_meta(client):
    assert client.get("/api/health").json() == {"status": "ok", "engine": "apms", "default_run": "disabled"}
    m = client.get("/api/meta").json()
    assert len(m["universe"]) == 12 and set(m["bands"]) == {"1", "2", "3", "4", "5"}
    src = (Path(__file__).resolve().parents[2] / "src/apms/compliance/rules.py").read_text()
    for rule in m["rules"]:
        assert rule["code"].split("_")[0] in src, rule  # rule ids exist in the real rule module


def test_results_come_from_verifier(client, done):
    r = client.get(f"/api/simulations/{done}/results").json()
    v = r["verification"]
    assert v["ok"] is True and v["active_breaches"] == 0 and v["unsuitable_trades"] == 0
    assert r["summary"]["audit_chain_valid"] is True
    assert r["summary"]["horizon_days"] == 63 and len(r["series"]) == 64
    assert r["summary"]["fills"] == v["fills_checked"]


def test_transactions_consistent_and_filterable(client, done):
    res = client.get(f"/api/simulations/{done}/results").json()
    t = client.get(f"/api/simulations/{done}/transactions?page_size=200").json()
    assert t["total"] == res["summary"]["fills"]
    first = t["items"][0]
    assert first["status"] == "EXECUTED" and first["approval_id"] and first["trigger"]
    cid = first["client_id"]
    f = client.get(f"/api/simulations/{done}/transactions?client_id={cid}&side={first['side']}").json()
    assert f["total"] >= 1 and all(i["client_id"] == cid and i["side"] == first["side"] for i in f["items"])
    rj = client.get(f"/api/simulations/{done}/transactions?kind=rejections").json()
    assert rj["total"] == res["summary"]["rejections"]


def test_clients_list_detail_and_nav_reconciles(client, done):
    lst = client.get(f"/api/simulations/{done}/clients?sort=final_nav_inr&desc=true").json()
    assert lst["total"] == 6
    navs = [i["final_nav_inr"] for i in lst["items"]]
    assert navs == sorted(navs, reverse=True)
    cid = lst["items"][0]["client_id"]
    d = client.get(f"/api/simulations/{done}/clients/{cid}").json()
    total = d["cash_inr"] + sum(h["value_inr"] for h in d["holdings"])
    assert abs(total - (d["final_nav_inr"] + d["pending_withdrawal_inr"])) < 1.0  # paise rounding only
    assert abs(sum(d["class_weights"].values()) - 1.0) < 1e-6
    assert len(d["series"]["nav_inr"]) == 64
    assert client.get(f"/api/simulations/{done}/clients/NOPE").status_code == 404
    band = lst["items"][0]["risk_band"]
    b = client.get(f"/api/simulations/{done}/clients?band={band}").json()
    assert all(i["risk_band"] == band for i in b["items"])


def test_suitability_holds_in_data(client, done):
    """No executed BUY is outside the client's permitted instruments (re-checked from API output only)."""
    t = client.get(f"/api/simulations/{done}/transactions?page_size=200").json()["items"]
    total = client.get(f"/api/simulations/{done}/transactions").json()["total"]
    pages = (total + 199) // 200
    for p in range(2, pages + 1):
        t += client.get(f"/api/simulations/{done}/transactions?page_size=200&page={p}").json()["items"]
    permitted = {}
    for c in client.get(f"/api/simulations/{done}/clients").json()["items"]:
        d = client.get(f"/api/simulations/{done}/clients/{c['client_id']}").json()
        permitted[c["client_id"]] = set(d["policy"]["permitted"]) if d["policy"] else set()
    assert t and all(x["instrument_id"] in permitted[x["client_id"]] for x in t if x["side"] == "BUY")


def test_comparison_risk_compliance_audit(client, done):
    c = client.get(f"/api/simulations/{done}/comparison").json()
    assert set(c["variants"]) == {"full_agent", "buy_and_hold", "calendar_only"}
    assert all(v["verification_ok"] and v["active_breaches"] == 0 for v in c["variants"].values())
    assert client.get(f"/api/simulations/{done}/results?variant=buy_and_hold").json()["variant"] == "buy_and_hold"
    rk = client.get(f"/api/simulations/{done}/risk").json()
    assert len(rk["clients"]) == 6 and sum(rk["band_distribution"].values()) == 6
    cp = client.get(f"/api/simulations/{done}/compliance").json()
    assert cp["verification"]["ok"] and cp["audit_chain_valid"] and len(cp["rules"]) == 13
    a = client.get(f"/api/simulations/{done}/audit?kind=FILL&page_size=5").json()
    assert a["items"] and all(i["kind"] == "FILL" and len(i["hash"]) == 64 for i in a["items"])


def test_determinism(client, done):
    r2 = client.post("/api/simulations", json={**SMALL, "variants": ["full_agent"]}).json()["id"]
    assert wait(client, r2)["status"] == "completed"
    a = client.get(f"/api/simulations/{done}/results").json()["summary"]
    b = client.get(f"/api/simulations/{r2}/results").json()["summary"]
    for k in ("fills", "rejections", "aum_end_inr", "audit_records"):
        assert a[k] == b[k]


def test_stress_scenario_runs_and_verifies(client):
    rid = client.post("/api/simulations", json={**SMALL, "scenario": "corrupt_feed", "horizon_days": 90}).json()["id"]
    assert wait(client, rid)["status"] == "completed"
    assert client.get(f"/api/simulations/{rid}/results").json()["verification"]["active_breaches"] == 0


@pytest.mark.parametrize("body", [
    {"horizon_days": 9999}, {"n_clients": 0}, {"n_clients": 101}, {"variants": []},
    {"variants": ["full_agent", "full_agent"]}, {"scenario": "moon_landing"}, {"bogus": 1}, {"market_seed": -1},
])
def test_invalid_requests_rejected(client, body):
    assert client.post("/api/simulations", json=body).status_code == 422


def test_unknown_ids_and_bad_params(client, done):
    assert client.get("/api/simulations/nope").status_code == 404
    assert client.get("/api/simulations/nope/results").status_code == 404
    assert client.get(f"/api/simulations/{done}/results?variant=bad").status_code == 422
    assert client.get(f"/api/simulations/{done}/transactions?page_size=9999").status_code == 422


def test_running_returns_409_and_failure_is_reported():
    gate = threading.Event()

    def slow(_req):
        gate.wait(10)
        raise RuntimeError("boom")

    with TestClient(create_app(_settings(), executor=slow)) as c:
        rid = c.post("/api/simulations", json=SMALL).json()["id"]
        time.sleep(0.2)
        assert c.get(f"/api/simulations/{rid}").json()["status"] == "running"
        assert c.get(f"/api/simulations/{rid}/results").status_code == 409
        gate.set()
        s = wait(c, rid)
        assert s["status"] == "failed" and "boom" in s["error"] and s["progress"] is None
        assert c.get(f"/api/simulations/{rid}/results").status_code == 500


def test_cors_only_for_allowed_origin(client):
    ok = client.get("/api/health", headers={"Origin": "https://good.example"})
    bad = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "https://good.example"
    assert "access-control-allow-origin" not in bad.headers


def test_eviction_keeps_default_and_bounds_memory():
    def fast(_req):
        return {"full_agent": {}}

    with TestClient(create_app(_settings(max_stored_runs=2, autorun_default=True), executor=fast)) as c:
        for _ in range(5):
            wait(c, c.post("/api/simulations", json=SMALL).json()["id"])
        ids = [r["id"] for r in c.get("/api/simulations").json()]
        assert "default" in ids and len(ids) <= 4


def test_benchmarks_file_served(client):
    b = client.get("/api/benchmarks")
    assert b.status_code == 200 and "oos_variants" in b.json()


def test_default_sample_run_matches_cli_numbers():
    """Default run through the API == `python -m apms run --clients-file data/sample/clients.json --verify`."""
    with TestClient(create_app(_settings(autorun_default=True))) as c:
        assert wait(c, "default", 180)["status"] == "completed"
        r = c.get("/api/simulations/default/results").json()
    assert (r["summary"]["fills"], r["summary"]["rejections"], r["summary"]["audit_records"]) == (7267, 34, 23336)
    assert r["verification"]["ok"] and r["verification"]["active_breaches"] == 0
    assert r["summary"]["clients"] == 50

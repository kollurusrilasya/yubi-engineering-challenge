"""REST routes. All data comes from real engine runs held in the RunManager."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

from api.schemas import Health, Page, SimulationRequest, SimulationStatus
from api.services import engine
from api.services.runs import DEFAULT_ID, Run

router = APIRouter(prefix="/api")

RULES = [  # mirrors the rule catalogue in src/apms/compliance/rules.py (checked by a test)
    ("R01_VALID", "hard", "known instrument, positive integer quantity, valid side, account not frozen"),
    ("R02_TRADEABLE", "hard", "instrument has a valid price today"),
    ("R03_DUPLICATE", "hard", "no repeated (client, day, instrument, side) or intent id"),
    ("R04_SUITABLE", "hard", "a BUY must be in the client's permitted instruments"),
    ("R05_NO_SHORT", "hard", "post-trade quantity must be >= 0"),
    ("R06_CASH", "hard", "post-trade settlement cash must be >= 0 after estimated costs"),
    ("R10_LIQUIDITY", "hard", "order notional <= 10% of average daily traded value"),
    ("R11_DE_RISK", "hard", "in DE_RISK mode only sells and cash buys are allowed"),
    ("L07_POSITION_CAP", "limit", "single-instrument weight cap (monotone cure)"),
    ("L08_CLASS_MAX", "limit", "asset-class maximum weight (monotone cure)"),
    ("L09_RISK_BUDGET", "limit", "ex-ante volatility budget (monotone cure)"),
    ("L10_ILLIQUID", "limit", "illiquid-asset cap (monotone cure)"),
    ("L12_CASH_FLOOR", "limit", "minimum cash weight/buffer (monotone cure)"),
]


def _mgr(request: Request):
    return request.app.state.runs


def _run(request: Request, run_id: str) -> Run:
    run = _mgr(request).get(run_id)
    if run is None:
        raise HTTPException(404, f"unknown simulation '{run_id}'")
    return run


def _ready(request: Request, run_id: str, variant: str | None) -> tuple[Run, dict[str, Any], str]:
    run = _run(request, run_id)
    if run.status == "failed":
        raise HTTPException(500, f"simulation failed: {run.error}")
    if run.status != "completed" or run.results is None:
        raise HTTPException(409, f"simulation is {run.status}; poll GET /api/simulations/{run.id}")
    v = variant or run.req.variants[0]
    if v not in run.results:
        raise HTTPException(404, f"variant '{v}' was not part of this run ({list(run.results)})")
    return run, run.results[v], v


def _page(items: list[dict], page: int, size: int) -> dict[str, Any]:
    return {"total": len(items), "page": page, "page_size": size,
            "items": items[(page - 1) * size: page * size]}


Variant = Query(default=None, pattern="^(buy_and_hold|calendar_only|full_agent)$")


@router.get("/health", response_model=Health)
def health(request: Request):
    d = _mgr(request).get(DEFAULT_ID)
    return {"status": "ok", "engine": "apms", "default_run": d.status if d else "disabled"}


@router.get("/meta")
def meta(request: Request):
    cfg = engine.get_cfg()
    return engine.clean({
        "data": "SYNTHETIC — not real market data",
        "universe": [{"id": i.id, "name": i.name, "asset_class": getattr(i.asset_class, "value", i.asset_class),
                      "risk_rating": i.risk_rating, "max_weight": i.max_weight, "illiquid": i.illiquid,
                      "international": i.international, "tags": list(i.tags)} for i in cfg.universe],
        "bands": {str(k): {"vol_budget": b.vol_budget, "drawdown_limit": b.drawdown_limit,
                           "min_cash_weight": b.min_cash_weight, "max_illiquid_weight": b.max_illiquid_weight,
                           "max_instrument_risk": b.max_instrument_risk,
                           "strategic": {str(getattr(c, "value", c)): w for c, w in b.strategic.items()}}
                  for k, b in cfg.bands.items()},
        "scenarios": ["base", "crisis", "rate_shock", "flash_crash", "liquidity_freeze", "corrupt_feed"],
        "variants": ["buy_and_hold", "calendar_only", "full_agent"],
        "limits": {"max_clients": 100, "max_horizon_days": 504, "min_horizon_days": 21},
        "rules": [{"code": c, "kind": k, "description": d} for c, k, d in RULES],
    })


# ---------------------------------------------------------------- simulations
@router.post("/simulations", status_code=202, response_model=SimulationStatus)
def start_simulation(req: SimulationRequest, request: Request, response: Response):
    run = _mgr(request).submit(req)
    response.headers["Location"] = f"/api/simulations/{run.id}"
    return run.status_dict()


@router.get("/simulations")
def list_simulations(request: Request):
    return [r.status_dict() for r in _mgr(request).list()]


@router.get("/simulations/{run_id}", response_model=SimulationStatus)
def simulation_status(run_id: str, request: Request):
    return _run(request, run_id).status_dict()


@router.get("/simulations/{run_id}/results")
def results(run_id: str, request: Request, variant: str | None = Variant):
    run, res, v = _ready(request, run_id, variant)
    return {"id": run.id, "variant": v, "params": run.req.model_dump(mode="json"),
            "summary": res["summary"], "verification": res["verification"],
            "analysis": res["analysis"], "series": res["series"],
            "rejection_codes": res["rejection_codes"], "agent_stats": res["agent_stats"],
            "allocation": _allocation(res)}


def _allocation(res: dict[str, Any]) -> dict[str, Any]:
    tot: dict[str, float] = {}
    inst: dict[str, float] = {}
    nav = 0.0
    for c in res["clients"].values():
        nav += c["final_nav_inr"] + c["pending_withdrawal_inr"]
        for h in c["holdings"]:
            tot[h["asset_class"]] = tot.get(h["asset_class"], 0.0) + h["value_inr"]
            inst[h["instrument_id"]] = inst.get(h["instrument_id"], 0.0) + h["value_inr"]
        tot["cash"] = tot.get("cash", 0.0) + c["cash_inr"]
    return {"by_asset_class_inr": tot, "by_instrument_inr": inst,
            "basis": "final-day holdings across all accounts, valued at the engine's last prices"}


@router.get("/simulations/{run_id}/comparison")
def comparison(run_id: str, request: Request):
    run, _, _ = _ready(request, run_id, None)
    rows = {v: {"median": r["analysis"]["median"], "worst_client_max_drawdown": r["analysis"]["worst_client_max_drawdown"],
                "excursion_share": r["analysis"]["excursion_share"],
                "excursion_episode_days": r["analysis"]["excursion_episode_days"],
                "annual_turnover": r["analysis"]["annual_turnover"],
                "cost_drag_bps_per_year": r["analysis"]["cost_drag_bps_per_year"],
                "fills": r["analysis"]["fills"], "rejections": r["analysis"]["rejections"],
                "verification_ok": r["verification"]["ok"],
                "active_breaches": r["verification"]["active_breaches"]}
            for v, r in run.results.items()}
    return {"id": run.id, "variants": rows,
            "note": "single-seed result; multi-seed statistics are in GET /api/benchmarks"}


@router.get("/simulations/{run_id}/clients")
def clients(run_id: str, request: Request, variant: str | None = Variant, q: str | None = None,
            band: int | None = Query(None, ge=1, le=5),
            sort: Literal["client_id", "final_nav_inr", "risk_band", "max_drawdown", "sharpe"] = "client_id",
            desc: bool = False, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100)):
    _, res, _ = _ready(request, run_id, variant)
    rows = []
    for c in res["clients"].values():
        p = c["performance"] or {}
        rows.append({k: c[k] for k in ("client_id", "display_name", "risk_band", "effective_band", "horizon_years",
                                       "initial_capital_inr", "monthly_flow_inr", "final_nav_inr", "fills",
                                       "rejections", "de_risk_days", "excursion_days", "current_excursions")}
                    | {"frozen": c["suitability"]["frozen"], "ann_return": p.get("ann_return"),
                       "ann_vol": p.get("ann_vol"), "sharpe": p.get("sharpe"), "max_drawdown": p.get("max_drawdown")})
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["client_id"].lower() or ql in r["display_name"].lower()]
    if band:
        rows = [r for r in rows if r["risk_band"] == band]
    rows.sort(key=lambda r: (r[sort] is None, r[sort]), reverse=desc)
    return _page(rows, page, page_size)


@router.get("/simulations/{run_id}/clients/{client_id}")
def client_detail(run_id: str, client_id: str, request: Request, variant: str | None = Variant):
    _, res, _ = _ready(request, run_id, variant)
    c = res["clients"].get(client_id)
    if c is None:
        raise HTTPException(404, f"unknown client '{client_id}'")
    return c


@router.get("/simulations/{run_id}/transactions")
def transactions(run_id: str, request: Request, variant: str | None = Variant,
                 kind: Literal["fills", "rejections"] = "fills", client_id: str | None = None,
                 instrument_id: str | None = None, side: Literal["BUY", "SELL"] | None = None,
                 day_from: int | None = Query(None, ge=0), day_to: int | None = Query(None, ge=0),
                 code: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    _, res, _ = _ready(request, run_id, variant)
    rows = res[kind]
    if client_id:
        rows = [r for r in rows if r["client_id"] == client_id]
    if instrument_id:
        rows = [r for r in rows if r["instrument_id"] == instrument_id]
    if side:
        rows = [r for r in rows if r["side"] == side]
    if day_from is not None:
        rows = [r for r in rows if r["day"] >= day_from]
    if day_to is not None:
        rows = [r for r in rows if r["day"] <= day_to]
    if code:
        rows = [r for r in rows if code in r.get("codes", [])]
    return _page(rows, page, page_size)


@router.get("/simulations/{run_id}/risk")
def risk(run_id: str, request: Request, variant: str | None = Variant):
    _, res, _ = _ready(request, run_id, variant)
    rows, by_band = [], {}
    for c in res["clients"].values():
        pol = c["policy"]
        row = {"client_id": c["client_id"], "display_name": c["display_name"], "risk_band": c["risk_band"],
               "effective_band": c["effective_band"], "ex_ante_vol": c["last_ex_ante_vol"],
               "vol_budget": pol["vol_budget"] if pol else None, "drawdown": c["last_drawdown"],
               "drawdown_limit": pol["drawdown_limit"] if pol else None, "de_risk": c["current_de_risk"],
               "current_excursions": c["current_excursions"], "excursion_days": c["excursion_days"],
               "de_risk_days": c["de_risk_days"], "class_weights": c["class_weights"]}
        rows.append(row)
        by_band.setdefault(str(c["risk_band"]), 0)
        by_band[str(c["risk_band"])] += 1
    alerts = [{"client_id": r["client_id"], "kind": "PASSIVE_EXCURSION",
               "detail": f"{r['current_excursions']} limit(s) currently exceeded by price drift"}
              for r in rows if r["current_excursions"]]
    alerts += [{"client_id": r["client_id"], "kind": "DE_RISK", "detail": "account is in DE_RISK mode"}
               for r in rows if r["de_risk"]]
    return {"clients": rows, "band_distribution": by_band, "alerts_at_end_of_horizon": alerts,
            "analysis": res["analysis"], "allocation": _allocation(res)}


@router.get("/simulations/{run_id}/compliance")
def compliance(run_id: str, request: Request, variant: str | None = Variant):
    run, res, v = _ready(request, run_id, variant)
    return {"id": run.id, "variant": v, "verification": res["verification"], "findings": res["findings"],
            "audit_chain_valid": res["summary"]["audit_chain_valid"],
            "audit_first_bad_record": res["summary"]["audit_first_bad_record"],
            "audit_records": res["summary"]["audit_records"], "audit_kind_counts": res["audit_kind_counts"],
            "rejection_codes": res["rejection_codes"],
            "verifier_note": "replayed from the audit log by code that shares nothing with the compliance gate; "
                             "zero breaches is reported only if this verifier says so",
            "rules": [{"code": c, "kind": k, "description": d} for c, k, d in RULES]}


@router.get("/simulations/{run_id}/audit")
def audit(run_id: str, request: Request, variant: str | None = Variant, kind: str | None = None,
          client_id: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    _, res, _ = _ready(request, run_id, variant)
    rows = res["audit"]
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if client_id:
        rows = [r for r in rows if r["payload"].get("client") == client_id]
    return _page(rows, page, page_size)


@router.get("/benchmarks")
def benchmarks():
    """The multi-seed benchmark file produced earlier by ``python -m apms benchmark`` (not recomputed here)."""
    if not engine.BENCHMARK_FILE.exists():
        raise HTTPException(404, "benchmark results file not found")
    return json.loads(engine.BENCHMARK_FILE.read_text())

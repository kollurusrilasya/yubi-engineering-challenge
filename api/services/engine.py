"""Thin adapter over the existing APMS engine. No business logic lives here:
everything is computed by ``apms`` (simulation, verifier, metrics) and only reshaped for JSON."""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from apms.agents.messages import Side  # noqa: F401  (re-exported for tests)
from apms.clients.generator import generate_clients, load_clients
from apms.config import load_config
from apms.domain.money import notional_paise
from apms.domain.policy import build_policy, instrument_exclusion_reason
from apms.finance.metrics import summarise
from apms.market.generator import generate_market
from apms.simulation.baselines import VARIANTS
from apms.simulation.benchmark import analyse
from apms.simulation.orchestrator import run_simulation
from apms.simulation.scenarios import build_scenario
from apms.simulation.verifier import verify_run

ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = ROOT / "yubi-challenge"
SAMPLE_CLIENTS = PROJECT_ROOT / "data" / "sample" / "clients.json"
BENCHMARK_FILE = PROJECT_ROOT / "benchmarks" / "results" / "benchmark_results.json"

_CFG = None


def get_cfg():
    global _CFG
    if _CFG is None:
        _CFG = load_config()
    return _CFG


def clean(o: Any) -> Any:
    """Make nested data strict-JSON safe (NaN/inf -> None, numpy -> python)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset)):
        return [clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return f if math.isfinite(f) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def _inr(paise: float) -> float:
    return round(paise / 100.0, 2)


def _variant_result(cfg, profiles, market, feed, variant: str) -> dict[str, Any]:
    r = run_simulation(cfg, profiles, market, feed=feed, strategy_cls=VARIANTS[variant])
    rep = verify_run(cfg, profiles, r.audit, r.ledger)
    analysis = analyse(cfg, profiles, market, r, rep)

    b, H = market.burn_in, r.flows_paise.shape[0]
    cash_idx = list(market.instrument_ids).index("CASH_LIQUID")
    rf = market.returns[b: b + H, cash_idx]
    nav = r.nav_paise.astype(float)
    aum = nav.sum(axis=1)
    exc_day = (r.excursions > 0).sum(axis=1)
    der_day = r.derisk.sum(axis=1)
    regimes = r.regimes
    series = [{"day": d, "aum_inr": _inr(aum[d]),
               "stress": bool(regimes[d - 1]) if d >= 1 else False,
               "clients_in_excursion": int(exc_day[d - 1]) if d >= 1 else 0,
               "clients_in_de_risk": int(der_day[d - 1]) if d >= 1 else 0} for d in range(H + 1)]

    # Prices the engine itself used on the last day, taken from its own audit trail.
    last_market = None
    for rec in r.audit.records("MARKET"):
        last_market = rec
    end_prices = {k: float(v) for k, v in last_market.payload["prices"].items()} if last_market else {}
    inst = {i.id: i for i in cfg.universe}
    frozen = r.agent_stats["suitability"]["frozen"]
    by_id = {p.client_id: p for p in profiles}

    fills_by_client: Counter = Counter(f.client_id for f in r.fills)
    rej_by_client: Counter = Counter(rj.intent.client_id for rj in r.rejections)

    clients: dict[str, Any] = {}
    for j, cid in enumerate(r.client_ids):
        p = by_id[cid]
        view = r.ledger.view(cid)
        holdings = []
        for iid, q in sorted(view.positions.items()):
            if q:
                v = notional_paise(q, end_prices[iid])
                holdings.append({"instrument_id": iid, "name": inst[iid].name,
                                 "asset_class": str(inst[iid].asset_class.value
                                                    if hasattr(inst[iid].asset_class, "value") else inst[iid].asset_class),
                                 "quantity": q / 1e6, "price": end_prices[iid], "value_inr": _inr(v),
                                 "_v": v})
        gross = view.cash_paise + sum(h["_v"] for h in holdings)
        for h in holdings:
            h["weight"] = h.pop("_v") / gross if gross else 0.0
        policy = None
        suit: dict[str, Any] = {"frozen": cid in frozen, "frozen_reason": frozen.get(cid)}
        if cid not in frozen:
            pol = build_policy(p, cfg.universe, cfg.bands, cfg.policy)
            band = cfg.bands[pol.effective_band]
            policy = {"requested_band": pol.requested_band, "effective_band": pol.effective_band,
                      "vol_budget": pol.vol_budget, "vol_target": pol.vol_target,
                      "drawdown_limit": pol.drawdown_limit, "min_cash_weight": pol.min_cash_weight,
                      "min_cash_buffer_inr": _inr(pol.min_cash_buffer_paise),
                      "max_illiquid_weight": pol.max_illiquid_weight,
                      "class_max": {str(k.value if hasattr(k, "value") else k): v for k, v in pol.class_max.items()},
                      "strategic": {str(k.value if hasattr(k, "value") else k): v for k, v in pol.strategic.items()},
                      "permitted": sorted(pol.permitted)}
            suit["excluded"] = [{"instrument_id": i.id, "reason": instrument_exclusion_reason(i, p, band)}
                                for i in cfg.universe if i.id not in pol.permitted]
        try:
            perf = summarise(nav[:, j], r.flows_paise[:, j].astype(float), rf).__dict__
        except ValueError:
            perf = None
        cls_w: dict[str, float] = {}
        for h in holdings:
            cls_w[h["asset_class"]] = cls_w.get(h["asset_class"], 0.0) + h["weight"]
        cls_w["cash"] = cls_w.get("cash", 0.0) + (view.cash_paise / gross if gross else 0.0)
        clients[cid] = {
            "client_id": cid, "display_name": p.display_name, "risk_band": p.risk_band,
            "effective_band": policy["effective_band"] if policy else None,
            "horizon_years": p.horizon_years, "initial_capital_inr": _inr(p.initial_cash_paise),
            "monthly_flow_inr": _inr(p.monthly_flow_paise),
            "restrictions": p.restrictions.model_dump(mode="json"),
            "suitability": suit, "policy": policy,
            "final_nav_inr": _inr(nav[-1, j]), "cash_inr": _inr(view.cash_paise),
            "pending_withdrawal_inr": _inr(view.pending_withdrawal_paise),
            "holdings": holdings, "class_weights": cls_w, "performance": perf,
            "fills": fills_by_client[cid], "rejections": rej_by_client[cid],
            "de_risk_days": int(r.derisk[:, j].sum()),
            "excursion_days": int((r.excursions[:, j] > 0).sum()),
            "current_excursions": int(r.excursions[-1, j]),
            "current_de_risk": bool(r.derisk[-1, j]),
            "last_ex_ante_vol": float(r.ex_ante_vol[-1, j]), "last_drawdown": float(r.drawdown[-1, j]),
            "series": {"nav_inr": [_inr(x) for x in nav[:, j]],
                       "drawdown": r.drawdown[:, j].tolist(), "ex_ante_vol": r.ex_ante_vol[:, j].tolist(),
                       "de_risk": r.derisk[:, j].astype(int).tolist(),
                       "excursions": r.excursions[:, j].tolist()},
        }

    trig = {rec.payload["intent_id"]: rec.payload["trigger"] for rec in r.audit.records("INTENT")}
    fills = [{"seq": i, "day": f.day, "client_id": f.client_id, "instrument_id": f.instrument_id,
              "instrument_name": inst[f.instrument_id].name, "side": f.side.value,
              "quantity": f.qty_micro / 1e6, "price": f.price, "notional_inr": _inr(f.notional_paise),
              "cost_inr": _inr(f.cost_paise), "status": "EXECUTED", "intent_id": f.intent_id,
              "approval_id": f.approval_id, "trigger": trig.get(f.intent_id),
              "compliance": "approved by Compliance (HMAC-signed) and re-verified by Execution"}
             for i, f in enumerate(r.fills)]
    rejections = [{"seq": i, "day": rj.intent.day, "client_id": rj.intent.client_id,
                   "instrument_id": rj.intent.instrument_id, "side": rj.intent.side.value,
                   "quantity": rj.intent.qty_micro / 1e6, "status": "REJECTED", "stage": rj.stage,
                   "codes": list(rj.codes), "detail": rj.detail, "trigger": trig.get(rj.intent.intent_id)}
                  for i, rj in enumerate(r.rejections)]

    # Retain the audit trail without the bulky MARKET snapshots (their count is kept).
    audit = [{"seq": a.seq, "day": a.day, "kind": a.kind, "agent": a.agent, "payload": a.payload,
              "hash": a.hash, "prev_hash": a.prev_hash} for a in r.audit if a.kind != "MARKET"]
    chain_ok, bad_at = r.audit.verify()
    kinds = Counter(a.kind for a in r.audit)

    summary = {
        "data": "SYNTHETIC — not real market data",
        "clients": len(r.client_ids), "horizon_days": H,
        "aum_start_inr": _inr(aum[0]), "aum_end_inr": _inr(aum[-1]),
        "net_flows_inr": _inr(float(r.flows_paise.sum())),
        "fills": len(r.fills), "rejections": len(r.rejections), "audit_records": len(r.audit),
        "audit_chain_valid": bool(chain_ok), "audit_first_bad_record": bad_at,
        "stress_days": int(regimes.sum()),
        "runtime_s": round(r.timings["total_s"], 3),
    }
    return clean({
        "summary": summary, "verification": rep.summary(),
        "findings": [f.__dict__ if hasattr(f, "__dict__") else str(f) for f in rep.findings[:200]],
        "analysis": analysis, "series": series, "clients": clients,
        "fills": fills, "rejections": rejections, "audit": audit,
        "audit_kind_counts": dict(kinds),
        "rejection_codes": dict(Counter(c for rj in r.rejections for c in rj.codes)),
        "agent_stats": r.agent_stats, "bus_stats": r.bus_stats,
    })


def execute(req) -> dict[str, Any]:
    cfg = get_cfg()
    profiles = (load_clients(SAMPLE_CLIENTS) if req.client_source == "sample"
                else generate_clients(req.n_clients, req.client_seed))
    if req.scenario:
        market, feed = build_scenario(cfg, req.scenario, req.market_seed, req.horizon_days)
    else:
        market = generate_market(cfg.universe, cfg.market, seed=req.market_seed, horizon_days=req.horizon_days)
        feed = None
    return {v: _variant_result(cfg, profiles, market, feed, v) for v in req.variants}

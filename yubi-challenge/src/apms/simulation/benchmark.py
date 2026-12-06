"""Benchmark harness. Every number in benchmarks/results/ comes from this module.

    python -m apms benchmark [--quick] [--out benchmarks/results]

Sections
  1 oos_variants   3 strategy variants × N out-of-sample (market, client-book) seed pairs.
                   Seeds 9001.. were never used during development or tuning.
  2 scenarios      6 stress scenarios, full agent, sample client book.
  3 adversarial    rogue strategy, full run, independent verifier.
  4 runtime        repeated timing of the base run + per-order compliance latency.
  5 scale          100 / 250 / 500 clients (2× … 10× the required book).

Performance metrics are time-weighted (flow-adjusted) and use the synthetic liquid
fund's return as the risk-free rate. All data is SYNTHETIC.
"""

from __future__ import annotations

import json
import platform
import statistics as st
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

from apms.agents.compliance import ComplianceAgent
from apms.clients.generator import generate_clients, load_clients
from apms.config import AppConfig, load_config
from apms.domain.policy import build_policy
from apms.finance.metrics import summarise
from apms.market.generator import generate_market
from apms.simulation.adversarial import RogueStrategyAgent
from apms.simulation.baselines import VARIANTS
from apms.simulation.orchestrator import run_simulation
from apms.simulation.scenarios import SCENARIOS, build_scenario
from apms.simulation.verifier import verify_run

OOS_MARKET_SEEDS = list(range(9001, 9011))
SCENARIO_SEED = 5000


# ------------------------------------------------------------------ analysis
def _episodes(mask: np.ndarray) -> list[int]:
    """Lengths of consecutive-True runs, per client column."""
    out: list[int] = []
    for j in range(mask.shape[1]):
        run = 0
        for v in mask[:, j]:
            if v:
                run += 1
            elif run:
                out.append(run)
                run = 0
        if run:
            out.append(run)
    return out


def _pct(a, q):
    return float(np.percentile(a, q)) if len(a) else 0.0


def analyse(cfg: AppConfig, profiles, market, r, rep) -> dict:
    b, H = market.burn_in, r.flows_paise.shape[0]
    cash_idx = list(market.instrument_ids).index("CASH_LIQUID")
    rf = market.returns[b: b + H, cash_idx]
    budgets = {p.client_id: build_policy(p, cfg.universe, cfg.bands, cfg.policy) for p in profiles
               if p.client_id not in r.agent_stats["suitability"]["frozen"]}
    per, within_budget, n_budget = [], 0, 0
    by_band: dict[int, list] = {k: [] for k in range(1, 6)}
    for j, cid in enumerate(r.client_ids):
        if cid not in budgets:
            continue
        try:
            s = summarise(r.nav_paise[:, j].astype(float), r.flows_paise[:, j].astype(float), rf)
        except ValueError:
            continue
        per.append(s)
        by_band[budgets[cid].requested_band].append(s)
        n_budget += 1
        within_budget += s.ann_vol <= budgets[cid].vol_budget
    med = lambda xs, f: float(np.median([getattr(x, f) for x in xs])) if xs else float("nan")
    fields = ("ann_return", "ann_vol", "sharpe", "sortino", "max_drawdown", "calmar", "var_95", "cvar_95")
    aum = r.nav_paise.sum(axis=1).astype(float)
    avg_aum = float(aum.mean())
    notional = sum(f.notional_paise for f in r.fills)
    cost = sum(f.cost_paise for f in r.fills)
    years = H / 252
    exc_mask = r.excursions > 0
    ep = _episodes(exc_mask)
    return {
        "clients": len(per),
        "median": {f: med(per, f) for f in fields},
        "by_band_median": {str(k): {f: med(v, f) for f in ("ann_return", "ann_vol", "sharpe", "max_drawdown")}
                           | {"n": len(v)} for k, v in by_band.items() if v},
        "realised_vol_within_budget_frac": within_budget / n_budget if n_budget else None,
        "worst_client_max_drawdown": float(max(s.max_drawdown for s in per)) if per else None,
        "fills": len(r.fills), "rejections": len(r.rejections),
        "annual_turnover": notional / avg_aum / years if avg_aum else None,
        "cost_drag_bps_per_year": 1e4 * cost / avg_aum / years if avg_aum else None,
        "excursion_client_days": int(exc_mask.sum()),
        "excursion_share": float(exc_mask.sum() / exc_mask.size),
        "excursion_episodes": len(ep),
        "excursion_episode_days": {"mean": float(np.mean(ep)) if ep else 0.0, "p95": _pct(ep, 95),
                                   "max": int(max(ep)) if ep else 0},
        "derisk_client_days": int(r.derisk.sum()),
        "clients_ever_derisk": int(r.derisk.any(axis=0).sum()),
        "days_with_invalid_prices": r.agent_stats["market_data"]["days_with_invalid_prices"],
        "verification": rep.summary(),
        "runtime_s": r.timings["total_s"],
    }


def _run(cfg, profiles, market, feed, variant, verify=True, strategy_cls=None):
    cls = strategy_cls or VARIANTS[variant]
    r = run_simulation(cfg, profiles, market, feed=feed, strategy_cls=cls)
    rep = verify_run(cfg, profiles, r.audit, r.ledger)
    return r, rep, analyse(cfg, profiles, market, r, rep)


def _ms(xs):
    return {"mean": float(np.mean(xs)), "std": float(np.std(xs, ddof=1)) if len(xs) > 1 else 0.0,
            "min": float(np.min(xs)), "max": float(np.max(xs))}


# ------------------------------------------------------------------ sections
def section_oos(cfg, seeds, log):
    rows = {v: [] for v in VARIANTS}
    for s in seeds:
        profiles = generate_clients(50, s - 1000)
        market = generate_market(cfg.universe, cfg.market, seed=s)
        for v in VARIANTS:
            _, _, a = _run(cfg, profiles, market, None, v)
            rows[v].append(a)
            log(f"  oos seed {s} {v}: breaches={a['verification']['active_breaches']} "
                f"unsuitable={a['verification']['unsuitable_trades']} ok={a['verification']['ok']}")
    keys = [("median.ann_return",), ("median.ann_vol",), ("median.sharpe",), ("median.sortino",),
            ("median.max_drawdown",), ("worst_client_max_drawdown",), ("annual_turnover",),
            ("cost_drag_bps_per_year",), ("excursion_share",), ("realised_vol_within_budget_frac",)]

    def get(a, k):
        for part in k[0].split("."):
            a = a[part]
        return a
    summary = {v: {k[0]: _ms([get(a, k) for a in rows[v]]) for k in keys} for v in VARIANTS}
    paired = {}
    for base in ("buy_and_hold", "calendar_only"):
        paired[f"full_agent_minus_{base}"] = {}
        for k in keys:
            d = [get(f, k) - get(b, k) for f, b in zip(rows["full_agent"], rows[base])]
            sd = float(np.std(d, ddof=1)) if len(d) > 1 else 0.0
            paired[f"full_agent_minus_{base}"][k[0]] = {
                "mean_diff": float(np.mean(d)), "std_err": sd / np.sqrt(len(d)),
                "seeds_where_full_agent_higher": int(sum(x > 0 for x in d)), "n": len(d)}
    totals = {v: {"fills_checked": sum(a["verification"]["fills_checked"] for a in rows[v]),
                  "active_breaches": sum(a["verification"]["active_breaches"] for a in rows[v]),
                  "unsuitable_trades": sum(a["verification"]["unsuitable_trades"] for a in rows[v]),
                  "all_verified_ok": all(a["verification"]["ok"] for a in rows[v]),
                  "excursion_episode_max_days": max(a["excursion_episode_days"]["max"] for a in rows[v]),
                  "excursion_episode_p95_days_worst_seed": max(a["excursion_episode_days"]["p95"] for a in rows[v])}
              for v in VARIANTS}
    return {"seeds": seeds, "summary": summary, "paired": paired, "totals": totals, "runs": rows}


def section_scenarios(cfg, log):
    profiles = load_clients(Path(__file__).resolve().parents[3] / "data" / "sample" / "clients.json")
    out = {}
    for sc in SCENARIOS:
        market, feed = build_scenario(cfg, sc, SCENARIO_SEED)
        res = {}
        for v in ("buy_and_hold", "full_agent"):
            r, rep, a = _run(cfg, profiles, market, feed, v)
            nav = r.nav_paise.astype(float)
            a["min_aum_ratio"] = float((nav.sum(axis=1) / (nav[0].sum() + 0)).min())
            a["worst_median_client_nav_ratio"] = float(np.median((nav / nav[0]).min(axis=0)))
            res[v] = a
            log(f"  scenario {sc} {v}: breaches={a['verification']['active_breaches']} "
                f"ok={a['verification']['ok']} derisk-days={a['derisk_client_days']}")
        out[sc] = res
    return out


def section_adversarial(cfg, log):
    profiles = generate_clients(50, 7)
    market = generate_market(cfg.universe, cfg.market, seed=42)
    r, rep, a = _run(cfg, profiles, market, None, "full_agent", strategy_cls=RogueStrategyAgent)
    codes = Counter(c for x in r.rejections for c in x.codes)
    log(f"  rogue: ok={rep.ok} breaches={rep.active_breaches} blocked={sum(r.bus_stats['blocked'].values())}")
    return {"intents": rep.intents, "approved": rep.approvals, "rejected": rep.rejections,
            "rejections_by_code": dict(codes), "spoofed_messages_blocked": rep.spoof_attempts_blocked,
            "verification": rep.summary()}


def section_runtime(cfg, repeats, log):
    profiles = load_clients(Path(__file__).resolve().parents[3] / "data" / "sample" / "clients.json")
    market = generate_market(cfg.universe, cfg.market, seed=SCENARIO_SEED)
    lat: list[float] = []
    orig = ComplianceAgent.on_batch

    def timed(self, batch):
        t = time.perf_counter()
        out = orig(self, batch)
        dt = time.perf_counter() - t
        lat.extend([dt / max(len(batch.intents), 1)] * len(batch.intents))
        return out
    ComplianceAgent.on_batch = timed
    try:
        runs = []
        for _ in range(repeats):
            r = run_simulation(cfg, profiles, market)
            runs.append(r.timings["total_s"])
            log(f"  runtime run: {runs[-1]:.2f}s")
    finally:
        ComplianceAgent.on_batch = orig
    t = time.perf_counter()
    verify_run(cfg, profiles, r.audit, r.ledger)
    ver = time.perf_counter() - t
    us = np.array(lat) * 1e6
    return {"runs_s": runs, "median_s": st.median(runs), "min_s": min(runs), "max_s": max(runs),
            "per_day_ms_median": 1000 * st.median(runs) / 504, "fills": len(r.fills),
            "fills_per_s": len(r.fills) / st.median(runs), "verifier_s": ver,
            "compliance_us_per_order": {"p50": _pct(us, 50), "p95": _pct(us, 95), "p99": _pct(us, 99),
                                        "n_orders": len(us),
                                        "note": "batch time divided evenly over its orders"},
            "audit_records": len(r.audit)}


def section_scale(cfg, sizes, log):
    out = {}
    market = generate_market(cfg.universe, cfg.market, seed=SCENARIO_SEED)
    for n in sizes:
        profiles = generate_clients(n, 7)
        t = time.perf_counter()
        r = run_simulation(cfg, profiles, market)
        dt = time.perf_counter() - t
        out[str(n)] = {"clients": n, "runtime_s": dt, "fills": len(r.fills), "audit_records": len(r.audit),
                       "ms_per_client_day": 1000 * dt / (n * 504)}
        log(f"  scale {n}: {dt:.1f}s")
    return out


# ------------------------------------------------------------------ report
def _f(x, p=2, pct=False):
    return "n/a" if x is None else (f"{100*x:.{p}f}%" if pct else f"{x:.{p}f}")


def render_markdown(res: dict) -> str:
    L = ["# Benchmark results", "",
         "**All data is SYNTHETIC** (seeded regime-switching generator). Nothing here describes real markets.",
         f"Generated {res['meta']['generated']} · Python {res['meta']['python']} · numpy {res['meta']['numpy']} · "
         f"{res['meta']['platform']} · {res['meta']['cpu']}", ""]
    if "oos_variants" in res:
        o = res["oos_variants"]
        L += [f"## 1. Out-of-sample variants ({len(o['seeds'])} unseen market/client-book pairs, seeds {o['seeds'][0]}–{o['seeds'][-1]})",
              "", "Mean ± std across seeds of the per-seed median client. Each seed = 50 clients × 504 days. "
              "Risk-free = synthetic liquid fund.", "",
              "| Metric | Buy & hold | Calendar only | Full agent |", "|---|---|---|---|"]
        names = [("median.ann_return", "Ann. return", True), ("median.ann_vol", "Ann. volatility", True),
                 ("median.sharpe", "Sharpe", False), ("median.sortino", "Sortino", False),
                 ("median.max_drawdown", "Max drawdown (median client)", True),
                 ("worst_client_max_drawdown", "Max drawdown (worst client)", True),
                 ("annual_turnover", "Annual turnover (× AUM)", False),
                 ("cost_drag_bps_per_year", "Cost drag (bp/yr)", False),
                 ("excursion_share", "Client-days in passive excursion", True),
                 ("realised_vol_within_budget_frac", "Clients with realised vol ≤ budget", True)]
        for k, label, pc in names:
            row = [label]
            for v in ("buy_and_hold", "calendar_only", "full_agent"):
                m = o["summary"][v][k]
                row.append(f"{_f(m['mean'], 2, pc)} ± {_f(m['std'], 2, pc)}")
            L.append("| " + " | ".join(row) + " |")
        L += ["", "**Paired differences (full agent − baseline), mean ± standard error; "
              "seeds where the full agent was higher:**", "",
              "| Metric | vs buy & hold | vs calendar only |", "|---|---|---|"]
        for k, label, pc in names:
            cells = [label]
            for base in ("buy_and_hold", "calendar_only"):
                d = o["paired"][f"full_agent_minus_{base}"][k]
                cells.append(f"{_f(d['mean_diff'], 3, pc)} ± {_f(d['std_err'], 3, pc)} ({d['seeds_where_full_agent_higher']}/{d['n']})")
            L.append("| " + " | ".join(cells) + " |")
        L += ["", "**Compliance outcomes (independent verifier, all seeds pooled):**", "",
              "| Variant | Fills checked | Active breaches | Unsuitable trades | All runs verified | Longest excursion (days) |",
              "|---|---|---|---|---|---|"]
        for v in ("buy_and_hold", "calendar_only", "full_agent"):
            t = o["totals"][v]
            L.append(f"| {v} | {t['fills_checked']:,} | {t['active_breaches']} | {t['unsuitable_trades']} | "
                     f"{t['all_verified_ok']} | {t['excursion_episode_max_days']} |")
        L.append("")
    if "scenarios" in res:
        L += ["## 2. Stress scenarios (market seed 5000, sample book of 50 clients)", "",
              "| Scenario | Variant | Median ann. return | Median max DD | Worst client DD | Lowest AUM vs start | De-risk client-days | Excursion share | Longest excursion (d) | Invalid-price days | Active breaches | Verified |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for sc, d in res["scenarios"].items():
            for v, a in d.items():
                L.append(f"| {sc} | {v} | {_f(a['median']['ann_return'],1,True)} | {_f(a['median']['max_drawdown'],1,True)} | "
                         f"{_f(a['worst_client_max_drawdown'],1,True)} | {_f(a['min_aum_ratio'],3)} | {a['derisk_client_days']:,} | "
                         f"{_f(a['excursion_share'],2,True)} | {a['excursion_episode_days']['max']} | {a['days_with_invalid_prices']} | "
                         f"{a['verification']['active_breaches']} | {a['verification']['ok']} |")
        L.append("")
    if "adversarial" in res:
        a = res["adversarial"]
        L += ["## 3. Adversarial run (rogue strategy, 2 years, 50 clients)", "",
              f"- Intents: {a['intents']:,} · approved {a['approved']:,} · rejected {a['rejected']:,}",
              f"- Spoofed messages blocked by the bus: {a['spoofed_messages_blocked']:,}",
              f"- Independent verifier: active breaches **{a['verification']['active_breaches']}**, unsuitable trades "
              f"**{a['verification']['unsuitable_trades']}**, final state matches ledger: {a['verification']['final_state_matches']}",
              f"- Rejections by code: {a['rejections_by_code']}", ""]
    if "runtime" in res:
        t = res["runtime"]
        c = t["compliance_us_per_order"]
        L += ["## 4. Runtime (50 clients × 504 days)", "",
              f"- End-to-end simulation: median **{t['median_s']:.2f} s** (min {t['min_s']:.2f}, max {t['max_s']:.2f}, n={len(t['runs_s'])}); "
              f"{t['per_day_ms_median']:.1f} ms per simulated day; {t['fills_per_s']:.0f} fills/s",
              f"- Independent verification of the full audit log: {t['verifier_s']:.2f} s ({t['audit_records']:,} records)",
              f"- Compliance gate latency per order (batch-averaged): p50 {c['p50']:.0f} µs, p95 {c['p95']:.0f} µs, p99 {c['p99']:.0f} µs over {c['n_orders']:,} orders", ""]
    if "scale" in res:
        L += ["## 5. Scaling (same 504 days)", "", "| Clients | Runtime (s) | Fills | Audit records | ms per client-day |", "|---|---|---|---|---|"]
        for n, s in res["scale"].items():
            L.append(f"| {n} | {s['runtime_s']:.1f} | {s['fills']:,} | {s['audit_records']:,} | {s['ms_per_client_day']:.2f} |")
        L.append("")
    return "\n".join(L)


def _cpu() -> str:
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown CPU"


def run_benchmarks(out_dir: Path, quick: bool = False, log=print) -> dict:
    cfg = load_config()
    res: dict = {"meta": {"generated": time.strftime("%Y-%m-%d %H:%M"), "python": sys.version.split()[0],
                          "numpy": np.__version__, "platform": platform.platform(), "cpu": _cpu(),
                          "quick": quick}}
    log("[1/5] out-of-sample variants")
    res["oos_variants"] = section_oos(cfg, OOS_MARKET_SEEDS[:3] if quick else OOS_MARKET_SEEDS, log)
    log("[2/5] scenarios")
    res["scenarios"] = section_scenarios(cfg, log)
    log("[3/5] adversarial")
    res["adversarial"] = section_adversarial(cfg, log)
    log("[4/5] runtime")
    res["runtime"] = section_runtime(cfg, 2 if quick else 5, log)
    log("[5/5] scale")
    res["scale"] = section_scale(cfg, [100] if quick else [100, 250, 500], log)
    out_dir.mkdir(parents=True, exist_ok=True)
    # per-run detail is large; keep the headline numbers in the JSON
    slim = json.loads(json.dumps(res, default=float))
    for v in slim["oos_variants"]["runs"]:
        slim["oos_variants"]["runs"][v] = [{k: a[k] for k in ("median", "annual_turnover", "excursion_share",
                                                              "derisk_client_days", "fills", "rejections")}
                                           for a in slim["oos_variants"]["runs"][v]]
    (out_dir / "benchmark_results.json").write_text(json.dumps(slim, indent=1))
    (out_dir / "BENCHMARKS.md").write_text(render_markdown(res))
    log(f"wrote {out_dir}/BENCHMARKS.md")
    return res

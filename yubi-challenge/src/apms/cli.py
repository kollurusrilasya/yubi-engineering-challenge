"""Command-line entry point.

    python -m apms run [--market-seed 42] [--client-seed 7] [--n-clients 50]
                       [--clients-file data/sample/clients.json] [--horizon 504]
                       [--out reports/run.json]

Prints a JSON summary. All data is synthetic.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from apms.clients.generator import generate_clients, load_clients
from apms.config import DEFAULT_CONFIG_DIR, load_config
from apms.market.generator import generate_market
from apms.simulation.orchestrator import run_simulation


def _summary(r, args) -> dict:
    nav = r.nav_paise.astype(float)
    total_start, total_end = nav[0].sum(), nav[-1].sum()
    return {
        "data": "SYNTHETIC — not real market data",
        "market_seed": args.market_seed,
        "clients": len(r.client_ids),
        "horizon_days": int(r.flows_paise.shape[0]),
        "runtime_s": round(r.timings["total_s"], 3),
        "aum_start_inr": round(total_start / 100, 2),
        "aum_end_inr": round(total_end / 100, 2),
        "net_flows_inr": round(float(r.flows_paise.sum()) / 100, 2),
        "fills": len(r.fills),
        "rejections": len(r.rejections),
        "audit_records": len(r.audit),
        "audit_chain_valid": r.audit.verify()[0],
        "stress_days": int(np.sum(r.regimes)),
        "client_days_in_passive_excursion": int((r.excursions > 0).sum()),
        "client_days_de_risk": int(r.derisk.sum()),
        "agents": r.agent_stats,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="apms", description="Autonomous Portfolio Management System")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run the multi-agent simulation")
    run.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR))
    run.add_argument("--market-seed", type=int, default=42)
    run.add_argument("--client-seed", type=int, default=7)
    run.add_argument("--n-clients", type=int, default=50)
    run.add_argument("--clients-file", default=None)
    run.add_argument("--horizon", type=int, default=None)
    run.add_argument("--out", default=None)
    run.add_argument("--verify", action="store_true",
                     help="independently replay the audit log and report breaches")
    bench = sub.add_parser("benchmark", help="run the full benchmark suite")
    bench.add_argument("--quick", action="store_true", help="reduced seeds / sizes")
    bench.add_argument("--out", default="benchmarks/results")
    args = ap.parse_args(argv)

    if args.cmd == "benchmark":
        from apms.simulation.benchmark import run_benchmarks
        run_benchmarks(Path(args.out), quick=args.quick, log=lambda m: print(m, flush=True))
        return 0

    cfg = load_config(args.config_dir)
    clients = load_clients(Path(args.clients_file)) if args.clients_file \
        else generate_clients(args.n_clients, args.client_seed)
    market = generate_market(cfg.universe, cfg.market, seed=args.market_seed, horizon_days=args.horizon)
    result = run_simulation(cfg, clients, market)
    summary = _summary(result, args)
    if args.verify:
        from apms.simulation.verifier import verify_run
        summary["independent_verification"] = verify_run(cfg, clients, result.audit, result.ledger).summary()
    text = json.dumps(summary, indent=2, default=str, ensure_ascii=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text)
    print(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

"""Independent post-hoc replay verifier.

Rebuilds every account from the audit log alone (plus the static config and the
client profiles) and re-checks every executed trade. It deliberately does NOT
import ``apms.compliance``, ``apms.domain.money``, ``apms.domain.policy`` or the
Ledger, so a bug in those modules cannot also hide itself here:

* notional uses exact rational arithmetic (``fractions.Fraction``), round-half-even;
* suitability and limits are re-derived from the raw configuration;
* the EWMA risk model is rebuilt from the audited daily prices.

Checks per FILL
  V01 the audit hash chain is intact (re-hashed here)
  V02 the fill has a prior APPROVED record for the same intent; each approval is used at most once
  V03 day / price / tradeable status match the audited market record
  V04 notional == qty × price exactly
  V05 cash ≥ 0 and quantity ≥ 0 after the fill
  V06 BUY only in instruments suitable for the client             → UNSUITABLE_TRADE
  V07 order ≤ max ADV participation                               → ACTIVE_BREACH
  V08 no non-cash BUY while the account is in DE_RISK              → ACTIVE_BREACH
  V09 monotone limits: no limit newly breached or worsened         → ACTIVE_BREACH
  V10 frozen accounts never trade
Global checks
  V11 every intent has exactly one compliance outcome
  V12 the replayed final state equals the live ledger (cash, positions, pending)
  V13 no FILL or APPROVED record written by the wrong agent
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from apms.config import AppConfig
from apms.domain.models import ClientProfile

CASH_ID = "CASH_LIQUID"
GENESIS = "0" * 64


@dataclass(frozen=True)
class Finding:
    kind: str
    day: int
    client: str | None
    detail: str


@dataclass
class VerificationReport:
    fills_checked: int = 0
    intents: int = 0
    approvals: int = 0
    rejections: int = 0
    spoof_attempts_blocked: int = 0
    findings: list[Finding] = field(default_factory=list)
    final_state_matches: bool | None = None

    @property
    def counts(self) -> dict[str, int]:
        return dict(Counter(f.kind for f in self.findings))

    @property
    def active_breaches(self) -> int:
        return self.counts.get("ACTIVE_BREACH", 0)

    @property
    def unsuitable_trades(self) -> int:
        return self.counts.get("UNSUITABLE_TRADE", 0)

    @property
    def ok(self) -> bool:
        return not self.findings and self.final_state_matches is not False

    def summary(self) -> dict:
        return {"ok": self.ok, "fills_checked": self.fills_checked, "intents": self.intents,
                "approvals": self.approvals, "rejections": self.rejections,
                "active_breaches": self.active_breaches, "unsuitable_trades": self.unsuitable_trades,
                "spoof_attempts_blocked": self.spoof_attempts_blocked,
                "findings_by_kind": self.counts, "final_state_matches": self.final_state_matches}


# ---------------------------------------------------------------- helpers
def _notional(qty: int, price: float) -> int:
    return round(Fraction(qty) * Fraction(price) / 10_000)   # Fraction rounding is half-even


def _chain_ok(records) -> tuple[bool, int | None]:
    prev = GENESIS
    for i, r in enumerate(records):
        body = {"seq": r.seq, "day": r.day, "kind": r.kind, "agent": r.agent, "payload": r.payload}
        h = hashlib.sha256(prev.encode() + json.dumps(body, sort_keys=True, separators=(",", ":"),
                                                     default=str).encode()).hexdigest()
        if r.seq != i or r.prev_hash != prev or r.hash != h:
            return False, i
        prev = h
    return True, None


@dataclass
class _Limits:
    permitted: frozenset
    caps: dict
    class_max: dict
    vol_budget: float
    max_illiquid: float
    min_cash_w: float
    buffer_paise: int


def _limits_for(p: ClientProfile, cfg: AppConfig) -> _Limits:
    ps = cfg.policy
    band_no = min(p.risk_band, ps.short_horizon_max_band) if p.horizon_years < ps.short_horizon_years \
        else p.risk_band
    b = cfg.bands[band_no]
    r = p.restrictions
    ok = set()
    for i in cfg.universe:
        if i.id == CASH_ID:
            ok.add(i.id)
            continue
        if i.risk_rating > b.max_instrument_risk:
            continue
        if i.international and r.no_international:
            continue
        if i.illiquid and (r.no_illiquid or b.max_illiquid_weight == 0.0):
            continue
        if set(i.tags) & set(r.exclude_tags) or i.id in r.exclude_ids:
            continue
        ok.add(i.id)
    return _Limits(
        permitted=frozenset(ok),
        caps={i.id: (i.max_weight if i.id in ok else 0.0) for i in cfg.universe},
        class_max={c.value: v for c, v in b.class_max.items()},
        vol_budget=b.vol_budget,
        max_illiquid=0.0 if r.no_illiquid else b.max_illiquid_weight,
        min_cash_w=b.min_cash_weight,
        buffer_paise=max(0, -p.monthly_flow_paise) * ps.withdrawal_buffer_months,
    )


class _Acct:
    __slots__ = ("cash", "pos", "pending", "mode", "frozen")

    def __init__(self, cash: int):
        self.cash, self.pos, self.pending, self.mode, self.frozen = cash, {}, 0, "NORMAL", False


def _violations(a: _Acct, lim: _Limits, prices, cov, cfg: AppConfig) -> dict[str, float]:
    ids = [i.id for i in cfg.universe]
    mv = [(_notional(a.pos.get(i, 0), prices[i]) if a.pos.get(i, 0) else 0) for i in ids]
    nav = a.cash + sum(mv)
    if nav <= 0:
        return {}
    w = np.array(mv, dtype=float) / nav
    cls = defaultdict(float)
    illiq = 0.0
    for k, inst in enumerate(cfg.universe):
        cls[inst.asset_class.value] += w[k]
        if inst.illiquid:
            illiq += w[k]
    cls["CASH"] += a.cash / nav
    cash_value = a.cash + mv[ids.index(CASH_ID)]
    vol = float(np.sqrt(max(float(w @ cov @ w), 0.0)))
    return {
        "POSITION_CAP": sum(max(0.0, w[k] - lim.caps[i]) for k, i in enumerate(ids)),
        "CLASS_MAX": sum(max(0.0, cls[c] - m) for c, m in lim.class_max.items()),
        "RISK_BUDGET": max(0.0, vol - lim.vol_budget),
        "ILLIQUID": max(0.0, illiq - lim.max_illiquid),
        "CASH_FLOOR": max(0.0, lim.min_cash_w - cls["CASH"])
        + max(0.0, lim.buffer_paise + a.pending - cash_value) / nav,
    }


# ---------------------------------------------------------------- main
def verify_run(cfg: AppConfig, profiles: Sequence[ClientProfile], audit, ledger=None,
               tol: float | None = None) -> VerificationReport:
    tol = float(cfg.agents["compliance"]["weight_tolerance"]) if tol is None else tol
    max_part = float(cfg.agents["compliance"]["max_adv_participation"])
    rep = VerificationReport()
    records = list(audit)
    ok, bad_at = _chain_ok(records)
    if not ok:
        rep.findings.append(Finding("AUDIT_CHAIN_BROKEN", -1, None, f"first bad record {bad_at}"))

    ids = [i.id for i in cfg.universe]
    inst = {i.id: i for i in cfg.universe}
    lim = {p.client_id: _limits_for(p, cfg) for p in profiles}
    acct = {p.client_id: _Acct(p.initial_cash_paise) for p in profiles}

    lam = ppy = None
    cov_daily = cov_annual = None
    prev_prices = None
    day, prices, tradeable, adv = None, {}, set(), {}
    intents: dict[str, int] = {}
    outcomes: Counter = Counter()
    approvals: dict[str, str] = {}   # approval_id -> intent_id
    used: set[str] = set()

    def find(kind, d, c, detail):
        rep.findings.append(Finding(kind, d, c, detail))

    for r in records:
        k, p = r.kind, r.payload
        if k == "RISK_MODEL_INIT":
            lam, ppy = float(p["lambda"]), int(p["periods_per_year"])
            cov_daily = np.array([[float(x) for x in row] for row in p["daily_cov"]])
            cov_annual = cov_daily * ppy
        elif k == "MARKET":
            day = r.day
            prices = {i: float(v) for i, v in p["prices"].items()}
            tradeable = set(p["tradeable"])
            adv = {i: float(v) for i, v in p["adv_paise"].items()}
            vec = np.array([prices[i] for i in ids])
            if prev_prices is not None and cov_daily is not None:
                ret = vec / prev_prices - 1.0
                cov_daily = lam * cov_daily + (1.0 - lam) * np.outer(ret, ret)
                cov_annual = cov_daily * ppy
            prev_prices = vec
        elif k == "ACCOUNT_FROZEN":
            if p["client"] in acct:
                acct[p["client"]].frozen = True
        elif k == "RISK_MODE":
            acct[p["client"]].mode = p["mode"]
        elif k == "CASHFLOW":
            a = acct[p["client"]]
            if p["amount_paise"] > 0:
                a.cash += p["amount_paise"]
            else:
                a.pending += -p["amount_paise"]
        elif k == "WITHDRAWAL_PAID":
            a = acct[p["client"]]
            a.cash -= p["amount_paise"]
            a.pending -= p["amount_paise"]
            if a.cash < 0 or a.pending < 0:
                find("INVARIANT", r.day, p["client"], "withdrawal overdrew cash or pending")
        elif k == "SPOOF_BLOCKED":
            rep.spoof_attempts_blocked += 1
        elif k == "INTENT":
            rep.intents += 1
            intents[p["intent_id"]] = intents.get(p["intent_id"], 0) + 1
        elif k == "APPROVED":
            if r.agent != "compliance":
                find("WRONG_AUTHOR", r.day, None, f"APPROVED written by {r.agent}")
            rep.approvals += 1
            outcomes[p["intent_id"]] += 1
            approvals[p["approval_id"]] = p["intent_id"]
        elif k == "REJECTED":
            if r.agent == "compliance":
                rep.rejections += 1
                outcomes[p["intent_id"]] += 1
        elif k == "FILL":
            rep.fills_checked += 1
            cid, iid, side, q = p["client"], p["instrument"], p["side"], p["qty_micro"]
            price = float(p["price"])
            if r.agent != "execution":
                find("WRONG_AUTHOR", r.day, cid, f"FILL written by {r.agent}")
                continue
            a, L = acct.get(cid), lim.get(cid)
            if a is None:
                find("UNKNOWN_CLIENT", r.day, cid, "fill for unknown client")
                continue
            # V02
            if approvals.get(p["approval_id"]) != p["intent_id"]:
                find("NO_APPROVAL", r.day, cid, f"fill {p['intent_id']} has no matching approval")
            if p["approval_id"] in used:
                find("DOUBLE_EXECUTION", r.day, cid, p["approval_id"])
            used.add(p["approval_id"])
            # V03
            if r.day != day or prices.get(iid) != price or iid not in tradeable:
                find("MARKET_MISMATCH", r.day, cid, f"{iid} fill not at audited tradeable price")
            # V10
            if a.frozen:
                find("FROZEN_TRADED", r.day, cid, iid)
            # V04
            n = _notional(q, price)
            if n != p["notional_paise"] or p["cost_paise"] < 0 or q <= 0:
                find("ACCOUNTING", r.day, cid, f"notional {p['notional_paise']} != {n}")
            # V06-V08 (order-level)
            if side == "BUY" and iid not in L.permitted:
                find("UNSUITABLE_TRADE", r.day, cid, f"BUY {iid}")
            if n > max_part * adv.get(iid, 0.0):
                find("ACTIVE_BREACH", r.day, cid, f"LIQUIDITY {iid}")
            if side == "BUY" and a.mode == "DE_RISK" and iid != CASH_ID:
                find("ACTIVE_BREACH", r.day, cid, f"DE_RISK BUY {iid}")
            # V09 (state-level, monotone)
            pre = _violations(a, L, prices, cov_annual, cfg)
            if side == "BUY":
                a.cash -= n + p["cost_paise"]
                a.pos[iid] = a.pos.get(iid, 0) + q
            else:
                a.cash += n - p["cost_paise"]
                a.pos[iid] = a.pos.get(iid, 0) - q
            if a.pos[iid] == 0:
                del a.pos[iid]
            # V05
            if a.cash < 0 or any(v < 0 for v in a.pos.values()):
                find("INVARIANT", r.day, cid, "negative cash or quantity")
            post = _violations(a, L, prices, cov_annual, cfg)
            for code in post:
                b, af = pre.get(code, 0.0), post[code]
                if (b <= tol and af > tol) or (b > tol and af > b + tol):
                    find("ACTIVE_BREACH", r.day, cid, f"{code} {b:.3g} -> {af:.3g} via {side} {iid}")

    # V11
    for iid_, n in intents.items():
        if outcomes.get(iid_, 0) != n:
            find("MISSING_OUTCOME", -1, None, f"intent {iid_}: {n} intents, {outcomes.get(iid_, 0)} outcomes")
    # V12
    if ledger is not None:
        match = True
        for cid, a in acct.items():
            v = ledger.view(cid)
            if v.cash_paise != a.cash or dict(v.positions) != a.pos or v.pending_withdrawal_paise != a.pending:
                match = False
                find("STATE_MISMATCH", -1, cid, "replayed state differs from ledger")
        rep.final_state_matches = match
    return rep

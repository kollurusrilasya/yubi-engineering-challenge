"""Agent-level tests: execution safeguards, compliance gate, separation of duties."""

import dataclasses

import numpy as np
import pytest

from apms.agents.compliance import ComplianceAgent
from apms.agents.execution import ExecutionAgent
from apms.agents.market_data import MarketDataAgent
from apms.agents.messages import (
    ApprovedOrder,
    DayStart,
    Fill,
    OrderBatch,
    OrderIntent,
    Rejection,
    RiskMode,
    RiskState,
    Side,
)
from apms.agents.strategy import StrategyAgent
from apms.agents.suitability import SuitabilityAgent
from apms.compliance.signing import ApprovalSigner
from apms.domain.account import Account
from apms.domain.models import ClientProfile, Restrictions
from apms.finance.costs import CostModel
from apms.ledger.ledger import Ledger


@pytest.fixture
def world(cfg, market):
    profiles = [
        ClientProfile(client_id="C001", display_name="Conservative", risk_band=1, horizon_years=10,
                      initial_cash_paise=10**10),
        ClientProfile(client_id="C002", display_name="Aggressive", risk_band=5, horizon_years=10,
                      initial_cash_paise=10**10, restrictions=Restrictions(no_illiquid=True)),
    ]
    cm = CostModel(3.0, 0.7)
    signer = ApprovalSigner(b"t" * 32)
    ledger = Ledger([Account(p.client_id, p.initial_cash_paise) for p in profiles])
    suit = SuitabilityAgent(cfg, profiles)
    mkt = MarketDataAgent(market)
    snap = mkt.on_day(DayStart(0))[0]
    comp = ComplianceAgent(cfg, ledger.reader(), suit, cm, signer)
    exe = ExecutionAgent(cfg, ledger, cm, signer)
    comp.on_snapshot(snap)
    exe.on_snapshot(snap)
    return dict(cfg=cfg, ledger=ledger, comp=comp, exe=exe, snap=snap, suit=suit, cm=cm, mkt=mkt)


def _intent(cid, iid, side, qty, day=0, n=""):
    return OrderIntent(f"{cid}-{day}-{iid}-{side.value}{n}", cid, day, iid, side, qty, "test")


def _run(world, intents, cid="C001"):
    out = world["comp"].on_batch(OrderBatch(cid, 0, tuple(intents), "test"))
    fills = []
    for o in out:
        if isinstance(o, ApprovedOrder):
            fills += world["exe"].on_approved(o)
    return out, fills


# ---------------- compliance gate ----------------


def test_unsuitable_buy_rejected(world):
    out, fills = _run(world, [_intent("C001", "SPEC_GROWTH", Side.BUY, 1_000_000)])
    assert isinstance(out[0], Rejection) and "R04_SUITABLE" in out[0].codes and not fills


def test_short_sell_rejected(world):
    out, _ = _run(world, [_intent("C001", "GSEC_SHORT", Side.SELL, 1_000_000)])
    assert "R05_NO_SHORT" in out[0].codes


def test_position_cap_rejected(world):
    # GSEC_LONG cap is 40% of NAV; try to put ~90% of NAV in it
    price = world["snap"].prices["GSEC_LONG"]
    qty = int(0.9 * 10**10 / (price * 100) * 1e6)
    out, _ = _run(world, [_intent("C001", "GSEC_LONG", Side.BUY, qty)])
    assert isinstance(out[0], Rejection)
    assert {"L07_POSITION_CAP", "R10_LIQUIDITY"} & set(out[0].codes)


def test_insufficient_cash_rejected(world):
    price = world["snap"].prices["CASH_LIQUID"]
    qty = int(2 * 10**10 / (price * 100) * 1e6)           # 2× the account's cash
    out, _ = _run(world, [_intent("C001", "CASH_LIQUID", Side.BUY, qty)])
    assert "R06_CASH" in out[0].codes


def test_duplicate_order_rejected(world):
    a = _intent("C001", "GSEC_SHORT", Side.BUY, 1_000_000)
    b = _intent("C001", "GSEC_SHORT", Side.BUY, 1_000_000, n="dup")   # same key, new id
    out, fills = _run(world, [a, b])
    assert isinstance(out[0], ApprovedOrder) and "R03_DUPLICATE" in out[1].codes
    assert len(fills) == 1


@pytest.mark.parametrize("qty", [0, -5, 1.5, True])
def test_invalid_quantity_rejected(world, qty):
    it = OrderIntent("x", "C001", 0, "GSEC_SHORT", Side.BUY, qty, "t")
    out, _ = _run(world, [it])
    assert "R01_VALID" in out[0].codes


def test_unknown_instrument_and_wrong_client_rejected(world):
    out, _ = _run(world, [_intent("C001", "NOT_REAL", Side.BUY, 1_000_000),
                          _intent("C002", "GSEC_SHORT", Side.BUY, 1_000_000)])
    assert all("R01_VALID" in o.codes for o in out)


def test_de_risk_mode_blocks_risky_buys(world):
    world["comp"].on_risk_state(RiskState("C002", 0, RiskMode.DE_RISK, 10**10, 0.3, 0.2, (), True))
    out, _ = _run(world, [_intent("C002", "EQ_LARGE", Side.BUY, 1_000_000),
                          _intent("C002", "CASH_LIQUID", Side.BUY, 1_000_000)], cid="C002")
    assert "R11_DE_RISK" in out[0].codes and isinstance(out[1], ApprovedOrder)


def test_untradeable_instrument_rejected(world):
    snap = dataclasses.replace(world["snap"], tradeable=world["snap"].tradeable - {"GSEC_SHORT"})
    world["comp"].on_snapshot(snap)
    out, _ = _run(world, [_intent("C001", "GSEC_SHORT", Side.BUY, 1_000_000)])
    assert "R02_TRADEABLE" in out[0].codes


# ---------------- execution safeguards ----------------


def _one_approval(world):
    out = world["comp"].on_batch(OrderBatch("C001", 0, (_intent("C001", "GSEC_SHORT", Side.BUY, 1_000_000),), "t"))
    assert isinstance(out[0], ApprovedOrder)
    return out[0]


def test_execution_rejects_forged_and_tampered(world):
    a = _one_approval(world)
    forged = dataclasses.replace(a, signature="0" * 64)
    tampered = dataclasses.replace(a, intent=dataclasses.replace(a.intent, qty_micro=10**12))
    assert world["exe"].on_approved(forged)[0].codes == ("E1_SIGNATURE",)
    assert world["exe"].on_approved(tampered)[0].codes == ("E1_SIGNATURE",)
    assert world["ledger"].view("C001").version == 0          # nothing executed


def test_execution_rejects_replay(world):
    a = _one_approval(world)
    assert isinstance(world["exe"].on_approved(a)[0], Fill)
    assert world["exe"].on_approved(a)[0].codes == ("E2_REPLAY",)


def test_execution_rejects_stale_version(world):
    a = _one_approval(world)
    world["ledger"].deposit("C001", 1)                        # account changed after approval
    assert world["exe"].on_approved(a)[0].codes == ("E5_STALE_VERSION",)


def test_execution_rejects_approval_from_previous_day(world):
    a = _one_approval(world)
    world["exe"].on_snapshot(world["mkt"].on_day(DayStart(1))[0])
    assert world["exe"].on_approved(a)[0].codes == ("E3_STALE_PRICE",)


def test_execution_ignores_non_approval_objects(world):
    raw = _intent("C001", "GSEC_SHORT", Side.BUY, 1_000_000)
    assert world["exe"].on_approved(raw) == []
    assert world["ledger"].view("C001").version == 0


# ---------------- separation of duties ----------------


def test_strategy_cannot_reach_execution_or_ledger_writes(world):
    s = StrategyAgent(world["cfg"], world["ledger"].reader(), world["suit"], world["cm"])
    refs = vars(s).values()
    assert not any(isinstance(v, (ExecutionAgent, Ledger)) for v in refs)
    assert not hasattr(s.ledger, "apply_fill")


def test_strategy_only_emits_order_batches(world):
    s = StrategyAgent(world["cfg"], world["ledger"].reader(), world["suit"], world["cm"])
    s.on_snapshot(world["snap"])
    out = s.on_risk_state(RiskState("C002", 0, RiskMode.NORMAL, 10**10, 0.0, 0.0, (), False))
    assert out and all(isinstance(o, OrderBatch) for o in out)
    sides = [i.side for i in out[0].intents]
    assert sides == sorted(sides, key=lambda x: x is Side.BUY)   # sells before buys


def test_market_agent_flags_bad_feed(cfg, market):
    feed = market.prices.copy()
    k = market.burn_in + 1
    feed[k, 5] = np.nan
    feed[k, 6] = -1.0
    agent = MarketDataAgent(market, feed=feed)
    agent.on_day(DayStart(0))
    snap = agent.on_day(DayStart(1))[0]
    bad = {market.instrument_ids[5], market.instrument_ids[6]}
    assert bad.isdisjoint(snap.tradeable) and set(snap.invalid_reasons) == bad
    assert np.isfinite(snap.cov_annual).all()

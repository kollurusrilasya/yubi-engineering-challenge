"""Bus, ledger, audit log and approval-signing tests."""

import dataclasses

import pytest

from apms.agents.bus import MessageBus
from apms.agents.messages import ApprovedOrder, Fill, OrderIntent, Side
from apms.compliance.signing import ApprovalSigner
from apms.domain.account import Account
from apms.domain.money import notional_paise
from apms.ledger.audit import AuditLog
from apms.ledger.ledger import Ledger, LedgerInvariantError, LedgerReader

# ---------------- bus ----------------


def test_bus_fifo_and_fanout_order():
    bus, seen = MessageBus(), []
    bus.subscribe(int, "a", lambda m: seen.append(("a", m)) or ([str(m)] if m < 2 else None))
    bus.subscribe(int, "b", lambda m: seen.append(("b", m)))
    bus.subscribe(str, "c", lambda m: seen.append(("c", m)))
    bus.publish(1)
    bus.publish(2)
    bus.drain()
    # message 1 reaches a then b; its output "1" is queued AFTER message 2
    assert seen == [("a", 1), ("b", 1), ("a", 2), ("b", 2), ("c", "1")]
    assert bus.delivered == {"a": 2, "b": 2, "c": 1}


def test_bus_message_storm_guard():
    bus = MessageBus(max_messages_per_drain=100)
    bus.subscribe(int, "loop", lambda m: [m + 1])
    bus.publish(0)
    with pytest.raises(RuntimeError):
        bus.drain()


# ---------------- ledger ----------------


def _fill(side, qty, price=100.0, cost=10, cid="C001", iid="X"):
    return Fill("A1", "I1", cid, 0, iid, side, qty, price, notional_paise(qty, price), cost)


def test_ledger_exact_cash_accounting():
    led = Ledger([Account("C001", 1_000_000)])
    led.apply_fill(_fill(Side.BUY, 50_000_000))        # 50 units @ ₹100 = 500,000 paise
    v = led.view("C001")
    assert v.cash_paise == 1_000_000 - 500_000 - 10
    assert v.positions["X"] == 50_000_000 and v.version == 1
    led.apply_fill(_fill(Side.SELL, 50_000_000))
    v = led.view("C001")
    assert v.cash_paise == 1_000_000 - 20 and "X" not in v.positions and v.version == 2


@pytest.mark.parametrize("fill", [
    _fill(Side.BUY, 200_000_000),                 # costs more than the cash available
    _fill(Side.SELL, 1),                          # selling something not held (short)
])
def test_ledger_rejects_invariant_violations_atomically(fill):
    led = Ledger([Account("C001", 1_000_000)])
    before = led.view("C001")
    with pytest.raises(LedgerInvariantError):
        led.apply_fill(fill)
    assert led.view("C001") == before             # unchanged, version not bumped


def test_ledger_rejects_inconsistent_notional_and_frozen():
    led = Ledger([Account("C001", 10**9)])
    bad = dataclasses.replace(_fill(Side.BUY, 1_000_000), notional_paise=1)
    with pytest.raises(LedgerInvariantError):
        led.apply_fill(bad)
    led.freeze("C001", "test")
    with pytest.raises(LedgerInvariantError):
        led.apply_fill(_fill(Side.BUY, 1_000_000))


def test_withdrawal_is_pending_until_cash_available():
    led = Ledger([Account("C001", 100)])
    led.request_withdrawal("C001", 250)
    assert led.settle_withdrawal("C001") == 100
    v = led.view("C001")
    assert v.cash_paise == 0 and v.pending_withdrawal_paise == 150


def test_reader_is_read_only():
    reader = Ledger([Account("C001", 100)]).reader()
    assert isinstance(reader, LedgerReader)
    for name in ("apply_fill", "deposit", "request_withdrawal", "settle_withdrawal", "freeze"):
        assert not hasattr(reader, name)
    with pytest.raises(AttributeError):
        reader.foo = 1
    with pytest.raises(TypeError):
        reader.view("C001").positions["X"] = 5     # views are immutable mappings


# ---------------- audit ----------------


def test_audit_chain_detects_tampering():
    log = AuditLog()
    for i in range(5):
        log.append(i, "FILL", "execution", {"n": i})
    assert log.verify() == (True, None)
    rec = log._records[2]
    log._records[2] = dataclasses.replace(rec, payload={"n": 999})
    assert log.verify() == (False, 2)


def test_audit_chain_detects_deletion():
    log = AuditLog()
    for i in range(4):
        log.append(i, "X", "a", {"i": i})
    del log._records[1]
    assert log.verify()[0] is False


# ---------------- signing ----------------


def _approved(signer, qty=1_000_000):
    it = OrderIntent("I1", "C001", 0, "X", Side.BUY, qty, "t")
    sig = signer.sign(it, "A1", 3, "r1", 100.0, 7)
    return ApprovedOrder(it, "A1", 3, "r1", 100.0, 7, sig)


def test_signature_roundtrip_and_tamper():
    s = ApprovalSigner(b"k" * 32)
    order = _approved(s)
    assert s.verify(order)
    bigger = dataclasses.replace(order, intent=dataclasses.replace(order.intent, qty_micro=10**12))
    assert not s.verify(bigger)
    assert not s.verify(dataclasses.replace(order, expected_ledger_version=4))
    assert not s.verify(dataclasses.replace(order, price=99.0))
    assert not ApprovalSigner(b"x" * 32).verify(order)      # forged with another key
    with pytest.raises(ValueError):
        ApprovalSigner(b"short")

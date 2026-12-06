"""Synchronous, deterministic message bus with sender authorisation.

* Subscribers register for a message TYPE.
* ``publish`` enqueues; ``drain`` delivers in strict FIFO order. A message is
  delivered to all its subscribers (in subscription order) before the next
  message is taken from the queue.
* Handlers return a list of new messages; the bus publishes them with the
  handler's registered agent name as the SOURCE. A message cannot choose its
  own source.
* ``restrict(type, sources)`` limits who may publish a type. A message from any
  other source is dropped before delivery and reported to taps as blocked.
  (Added after the Phase 3 rogue-strategy run: without it a compromised
  strategy could inject fabricated Fill / ApprovedOrder messages that the audit
  recorder logged as genuine — DEVELOPMENT_LOG B8.)

FIFO + fixed subscription order ⇒ the same inputs always produce the same
sequence of deliveries (determinism invariant I8). No threads, no async.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Iterable
from typing import Any

Handler = Callable[[Any], Iterable[Any] | None]
Tap = Callable[[Any, str, bool], None]       # (message, source, allowed)


class MessageBus:
    def __init__(self, max_messages_per_drain: int = 5_000_000):
        self._subs: dict[type, list[tuple[str, Handler]]] = {}
        self._queue: deque[tuple[Any, str]] = deque()
        self._taps: list[Tap] = []
        self._allowed: dict[type, frozenset[str]] = {}
        self.delivered: Counter[str] = Counter()     # per-agent delivery counts
        self.published: Counter[str] = Counter()     # per-message-type counts
        self.blocked: Counter[str] = Counter()       # "source:Type" of unauthorised publishes
        self._limit = max_messages_per_drain

    def subscribe(self, msg_type: type, agent_name: str, handler: Handler) -> None:
        self._subs.setdefault(msg_type, []).append((agent_name, handler))

    def restrict(self, msg_type: type, sources: Iterable[str]) -> None:
        self._allowed[msg_type] = frozenset(sources)

    def tap(self, fn: Tap) -> None:
        """Observe every publish attempt (used by the audit recorder)."""
        self._taps.append(fn)

    def publish(self, msg: Any, source: str = "external") -> bool:
        allowed_sources = self._allowed.get(type(msg))
        allowed = allowed_sources is None or source in allowed_sources
        for t in self._taps:
            t(msg, source, allowed)
        if not allowed:
            self.blocked[f"{source}:{type(msg).__name__}"] += 1
            return False
        self.published[type(msg).__name__] += 1
        self._queue.append((msg, source))
        return True

    def drain(self) -> int:
        n = 0
        while self._queue:
            n += 1
            if n > self._limit:
                raise RuntimeError("message storm: drain limit exceeded")
            msg, _src = self._queue.popleft()
            for agent_name, handler in self._subs.get(type(msg), ()):
                self.delivered[agent_name] += 1
                out = handler(msg)
                if out:
                    for m in out:
                        self.publish(m, source=agent_name)
        return n

"""In-memory run store with a single background worker.

A run is a real call to the existing engine (typically 6-9 s per strategy variant); the client
polls ``GET /api/simulations/{id}``. One worker thread keeps CPU use predictable on small hosts.
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from api.schemas import SimulationRequest

DEFAULT_ID = "default"


@dataclass
class Run:
    id: str
    req: SimulationRequest
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    results: dict[str, Any] | None = None

    def status_dict(self) -> dict[str, Any]:
        end = self.finished_at or time.time()
        return {"id": self.id, "status": self.status, "params": self.req.model_dump(mode="json"),
                "created_at": self.created_at, "started_at": self.started_at,
                "finished_at": self.finished_at,
                "elapsed_s": round(end - self.started_at, 2) if self.started_at else None,
                "error": self.error, "variants": list(self.req.variants),
                "primary_variant": self.req.variants[0], "progress": None}


class RunManager:
    def __init__(self, executor_fn: Callable[[SimulationRequest], dict[str, Any]], max_stored: int = 4):
        self._fn = executor_fn
        self._max = max_stored
        self._runs: dict[str, Run] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="apms-run")

    def submit(self, req: SimulationRequest, run_id: str | None = None) -> Run:
        run = Run(id=run_id or uuid.uuid4().hex[:12], req=req)
        with self._lock:
            self._runs[run.id] = run
            self._evict()
        self._pool.submit(self._work, run)
        return run

    def _work(self, run: Run) -> None:
        run.status, run.started_at = "running", time.time()
        try:
            run.results = self._fn(run.req)
            run.status = "completed"
        except Exception as exc:  # reported to the client, never swallowed silently
            run.status, run.error = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            run.finished_at = time.time()

    def _evict(self) -> None:
        user = [r for r in self._runs.values() if r.id != DEFAULT_ID and r.status in ("completed", "failed")]
        user.sort(key=lambda r: r.created_at)
        while len(user) > self._max:
            self._runs.pop(user.pop(0).id, None)

    def get(self, run_id: str) -> Run | None:
        with self._lock:
            return self._runs.get(run_id)

    def list(self) -> list[Run]:
        with self._lock:
            return sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)

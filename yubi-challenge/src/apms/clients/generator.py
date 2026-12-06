"""Synthetic client-book generator and loader.

Generated clients are labelled "Synthetic Client NN" — they are not real people.
The same seed always produces the same book; a different seed (or a JSON file)
gives an out-of-sample book.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from apms.domain.models import ClientProfile, Restrictions

MIN_NAV_INR = 10_00_000        # ₹10 lakh
MAX_NAV_INR = 5_00_00_000      # ₹5 crore


def generate_clients(n: int, seed: int) -> list[ClientProfile]:
    if n <= 0:
        raise ValueError("n must be positive")
    rng = np.random.Generator(np.random.PCG64(seed))
    # Round-robin bands guarantee every band is represented; then shuffle.
    bands = [(k % 5) + 1 for k in range(n)]
    rng.shuffle(bands)
    clients: list[ClientProfile] = []
    for k in range(n):
        nav_inr = math.exp(rng.uniform(math.log(MIN_NAV_INR), math.log(MAX_NAV_INR)))
        nav_paise = int(round(nav_inr)) * 100
        u = rng.random()
        if u < 0.40:
            flow = 0
        elif u < 0.75:
            flow = int(nav_paise * rng.uniform(0.002, 0.010))      # contribution
        else:
            flow = -int(nav_paise * rng.uniform(0.002, 0.006))     # withdrawal
        tags: list[str] = []
        if rng.random() < 0.20:
            tags.append("esg_flagged")
        if rng.random() < 0.15:
            tags.append("speculative")
        clients.append(ClientProfile(
            client_id=f"C{k + 1:03d}",
            display_name=f"Synthetic Client {k + 1:02d}",
            risk_band=int(bands[k]),
            horizon_years=float(round(rng.uniform(1.0, 25.0), 1)),
            initial_cash_paise=nav_paise,
            monthly_flow_paise=flow,
            restrictions=Restrictions(
                no_international=bool(rng.random() < 0.15),
                no_illiquid=bool(rng.random() < 0.15),
                exclude_tags=tuple(tags),
            ),
        ))
    return clients


def save_clients(clients: list[ClientProfile], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([c.model_dump(mode="json") for c in clients], indent=2))


def load_clients(path: Path) -> list[ClientProfile]:
    """Load and validate a client book. Raises on malformed records or duplicate ids."""
    raw = json.loads(Path(path).read_text())
    if not isinstance(raw, list):
        raise ValueError("client file must contain a JSON list")
    clients = [ClientProfile.model_validate(r) for r in raw]
    ids = [c.client_id for c in clients]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate client_id in client file")
    return clients

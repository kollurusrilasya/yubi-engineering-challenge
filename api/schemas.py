"""Pydantic request/response models for the API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Variant = Literal["buy_and_hold", "calendar_only", "full_agent"]
Scenario = Literal["base", "crisis", "rate_shock", "flash_crash", "liquidity_freeze", "corrupt_feed"]
Status = Literal["queued", "running", "completed", "failed"]


class SimulationRequest(BaseModel):
    """Parameters the existing engine genuinely supports (see ``apms.cli`` / ``apms.simulation``)."""

    model_config = ConfigDict(extra="forbid")

    market_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    client_seed: int = Field(default=7, ge=0, le=2**31 - 1, description="used only when client_source='generated'")
    client_source: Literal["sample", "generated"] = "sample"
    n_clients: int = Field(default=50, ge=1, le=100, description="used only when client_source='generated'")
    horizon_days: int = Field(default=504, ge=21, le=504)
    scenario: Scenario | None = Field(default=None, description="stress scenario; omit for the plain generated market")
    variants: list[Variant] = Field(default_factory=lambda: ["full_agent"], min_length=1, max_length=3)

    @field_validator("variants")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("variants must be unique")
        return v


class SimulationStatus(BaseModel):
    id: str
    status: Status
    params: dict[str, Any]
    created_at: float
    started_at: float | None = None
    finished_at: float | None = None
    elapsed_s: float | None = None
    error: str | None = None
    variants: list[str]
    primary_variant: str
    # The engine exposes no progress callback, so none is reported (no fabricated percentage).
    progress: None = None


class Page(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[dict[str, Any]]


class Health(BaseModel):
    status: Literal["ok"]
    engine: str
    default_run: Status | Literal["disabled"]

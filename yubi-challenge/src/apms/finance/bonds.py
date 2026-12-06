"""Fixed-income return mechanics.

Yield dynamics — Ornstein–Uhlenbeck (Vasicek), Euler step with Δt = 1/252:
    y_{t+1} = y_t + κ(θ − y_t)Δt + σ √Δt · ε,    ε ~ N(0, 1)

Daily return of a bond index with modified duration D and convexity C
(second-order Taylor expansion of price in yield, plus carry):
    r_t ≈ y_{t−1}·Δt − D·Δy_t + ½·C·(Δy_t)²
"""

from __future__ import annotations


def ou_step(y: float, theta: float, kappa: float, sigma: float, dt: float, shock: float) -> float:
    return y + kappa * (theta - y) * dt + sigma * (dt ** 0.5) * shock


def bond_return(y_prev: float, y_new: float, duration: float, convexity: float, dt: float) -> float:
    dy = y_new - y_prev
    return y_prev * dt - duration * dy + 0.5 * convexity * dy * dy

# Financial model and mathematical assumptions

All data is **synthetic**. Parameters live in `config/*.toml` and are assumptions, not calibrations to any real market or regulator. Δt = 1/252.

## 1. Market generator (`market/generator.py`)
- **Regime** sₜ ∈ {calm, stress}: two-state Markov chain, daily switching probabilities 0.4% (calm→stress) and 1.67% (stress→calm), so stress lasts about 60 days on average.
- **Equity factor:** fₜ = σ_f(s)·√Δt·zₜ with zₜ ~ Student-t(ν = 5) rescaled to unit variance (fat tails). Equity-like asset *i*: rᵢₜ = (αᵢ + βᵢ·μ_f(s))Δt + βᵢ·fₜ + σ_idio·√Δt·εᵢₜ (+ jump for the speculative basket). Gold has a negative stress beta.
- **Yields and spreads:** Ornstein–Uhlenbeck, y_{t+1} = yₜ + κ(θ − yₜ)Δt + σ√Δt·ε, with larger σ in stress; credit spreads have regime-dependent long-run means and shocks correlated with the equity factor.
- **Bond index return** (duration–convexity): rₜ ≈ yₜ₋₁Δt − D·Δyₜ + ½C·(Δyₜ)², where y = government yield + spread.
- **Cash:** rₜ = y_short,t₋₁·Δt. Returns are floored at −95%.
- Fully determined by (seed, config).

## 2. Risk model (`finance/risk.py`)
- EWMA covariance (RiskMetrics): Σₜ = λΣₜ₋₁ + (1−λ)rₜrₜᵀ, λ = 0.94, annualised ×252; warm-started from a 250-day burn-in that precedes the managed period (no look-ahead; tested).
- Portfolio volatility σₚ = √(wᵀΣw). Historical VaR/CVaR at 95%. Drawdown DDₜ = 1 − NAVₜ / maxₛ≤ₜ NAVₛ, computed on the flow-adjusted wealth index Iₜ = Iₜ₋₁·NAVₜ/(NAVₜ₋₁ + Fₜ) so contributions and withdrawals do not look like gains or losses.

## 3. Suitability (`domain/policy.py`)
Client profile → Investment Policy. Rules: effective band is capped at 2 when the horizon is under 3 years; an instrument is permitted only if its risk rating ≤ the band's maximum, it is not excluded by the client's restrictions (international, illiquid, tags, ids), and the cash instrument can never be excluded. Band table in `config/risk_bands.toml` (volatility budget 4%–18%, drawdown limit 5%–25%, class caps, illiquid cap, minimum cash).

## 4. Allocation (`finance/allocation.py`)
1. **Class level:** start from the band's strategic mix; classes with no permitted instrument get 0.
2. **Projection:** find λ with Σᵢ clip(λxᵢ, loᵢ, hiᵢ) = 1. The function is piecewise linear and non-decreasing in λ, so it is solved exactly at the breakpoints. This keeps zero targets at zero and preserves the ratios of unconstrained weights (a Euclidean projection would add weight to excluded classes).
3. **Instrument level:** split each class by inverse volatility (wᵢ ∝ 1/σᵢ), then project onto per-instrument caps.
4. **Illiquid cap:** scale illiquid holdings down; excess goes to cash.
5. **Volatility targeting:** if σₚ exceeds the target (85% of the client's budget; half of that in DE_RISK), scale all non-cash weights by k ∈ [0,1] found by bisection; the remainder goes to cash.
6. **Soft vs hard limits:** targets use 95% of the hard caps so ordinary daily moves do not cause constant excursions.

## 5. Rebalancing (`agents/strategy.py`)
Triggers in priority order: initial investment, risk-mode change, passive excursion, withdrawal cash need, monthly calendar (every 21 days), weight drift (> 5 pp absolute, or > 25% relative for targets ≥ 5%). Trades below max(₹5,000, 0.25% of NAV) are skipped (except full exits). Each order is capped at 95% of the 10%-of-ADV limit, so large moves in illiquid assets are spread over days. Sells are ordered most-overweight first.

## 6. Transaction costs (`finance/costs.py`)
cost = N·(commission_bps + half_spread_bps)/10⁴ + Y·σ_daily·√(N/ADV)·N, with commission 3 bp and impact coefficient Y = 0.7. Rounded **up** to the paisa. The same function is used for the compliance estimate and for execution, so Execution can check for exact equality.

## 7. Performance metrics (`finance/metrics.py`)
Time-weighted return rₜ = NAVₜ/(NAVₜ₋₁ + Fₜ) − 1; geometric annualised return; volatility = std·√252; Sharpe = mean(r − r_f)/std(r − r_f)·√252 with r_f the synthetic liquid-fund return; Sortino with downside deviation; Calmar; max drawdown.

## 8. Money (`domain/money.py`)
Cash in integer paise, holdings in integer micro-units. Notional = qty·price/10⁴ rounded half-even (exact `Decimal` arithmetic); quantities for a budget are floored, so a buy never exceeds its budget.

## 9. Compliance rules (`compliance/rules.py`)
Hard rules R01 valid, R02 tradeable, R03 duplicate, R04 suitable, R05 no short, R06 cash, R10 liquidity (≤ 10% of ADV), R11 DE_RISK. Limit rules L07 position cap, L08 class cap, L09 volatility budget, L10 illiquid cap, L12 cash floor, each with a violation amount v ≥ 0 and the **monotone-cure principle**: v_pre ≤ tol ⇒ v_post ≤ tol (never create a breach); v_pre > tol ⇒ v_post ≤ v_pre + tol (never worsen an excursion).

## 10. Risk mode (`agents/risk.py`)
NORMAL → DE_RISK when drawdown exceeds the band limit; DE_RISK → NORMAL when drawdown < 50% of the limit, or after a 63-day cool-down if drawdown is back inside the limit (the high-water mark then resets). In DE_RISK only sells and cash buys are permitted.

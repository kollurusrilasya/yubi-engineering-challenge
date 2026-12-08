export type Variant = "buy_and_hold" | "calendar_only" | "full_agent";
export const VARIANT_LABEL: Record<Variant, string> = {
  buy_and_hold: "Buy & hold", calendar_only: "Calendar only", full_agent: "Full agent",
};

export interface Verification {
  ok: boolean; fills_checked: number; intents: number; approvals: number; rejections: number;
  active_breaches: number; unsuitable_trades: number; spoof_attempts_blocked: number;
  findings_by_kind: Record<string, number>; final_state_matches: boolean | null;
}
export interface RunSummary {
  data: string; clients: number; horizon_days: number; aum_start_inr: number; aum_end_inr: number;
  net_flows_inr: number; fills: number; rejections: number; audit_records: number;
  audit_chain_valid: boolean; audit_first_bad_record: number | null; stress_days: number; runtime_s: number;
}
export interface Perf { ann_return: number; ann_vol: number; sharpe: number; sortino: number; max_drawdown: number; calmar: number | null; var_95: number; cvar_95: number }
export interface Analysis {
  clients: number; median: Perf; worst_client_max_drawdown: number | null; fills: number; rejections: number;
  annual_turnover: number | null; cost_drag_bps_per_year: number | null; excursion_client_days: number;
  excursion_share: number; excursion_episodes: number; excursion_episode_days: { mean: number; p95: number; max: number };
  derisk_client_days: number; clients_ever_derisk: number; realised_vol_within_budget_frac: number | null;
  days_with_invalid_prices: number; verification: Verification; runtime_s: number;
  by_band_median: Record<string, { ann_return: number; ann_vol: number; sharpe: number; max_drawdown: number; n: number }>;
}
export interface SeriesPoint { day: number; aum_inr: number; stress: boolean; clients_in_excursion: number; clients_in_de_risk: number }
export interface Allocation { by_asset_class_inr: Record<string, number>; by_instrument_inr: Record<string, number>; basis: string }
export interface Results {
  id: string; variant: Variant; params: Record<string, unknown>; summary: RunSummary; verification: Verification;
  analysis: Analysis; series: SeriesPoint[]; rejection_codes: Record<string, number>;
  agent_stats: Record<string, Record<string, unknown>>; allocation: Allocation;
}
export interface Page<T> { total: number; page: number; page_size: number; items: T[] }
export interface ClientRow {
  client_id: string; display_name: string; risk_band: number; effective_band: number | null; horizon_years: number;
  initial_capital_inr: number; monthly_flow_inr: number; final_nav_inr: number; fills: number; rejections: number;
  de_risk_days: number; excursion_days: number; current_excursions: number; frozen: boolean;
  ann_return: number | null; ann_vol: number | null; sharpe: number | null; max_drawdown: number | null;
}
export interface Holding { instrument_id: string; name: string; asset_class: string; quantity: number; price: number; value_inr: number; weight: number }
export interface Policy {
  requested_band: number; effective_band: number; vol_budget: number; vol_target: number; drawdown_limit: number;
  min_cash_weight: number; min_cash_buffer_inr: number; max_illiquid_weight: number;
  class_max: Record<string, number>; strategic: Record<string, number>; permitted: string[];
}
export interface ClientDetail extends Omit<ClientRow, "frozen" | "ann_return" | "ann_vol" | "sharpe" | "max_drawdown"> {
  restrictions: { no_international: boolean; no_illiquid: boolean; exclude_tags: string[]; exclude_ids: string[] };
  suitability: { frozen: boolean; frozen_reason: string | null; excluded?: { instrument_id: string; reason: string }[] };
  policy: Policy | null; cash_inr: number; pending_withdrawal_inr: number; holdings: Holding[];
  class_weights: Record<string, number>; performance: Perf | null; current_de_risk: boolean;
  last_ex_ante_vol: number; last_drawdown: number;
  series: { nav_inr: number[]; drawdown: number[]; ex_ante_vol: number[]; de_risk: number[]; excursions: number[] };
}
export interface Fill {
  seq: number; day: number; client_id: string; instrument_id: string; instrument_name: string; side: "BUY" | "SELL";
  quantity: number; price: number; notional_inr: number; cost_inr: number; status: "EXECUTED"; intent_id: string;
  approval_id: string; trigger: string | null; compliance: string;
}
export interface Rejected {
  seq: number; day: number; client_id: string; instrument_id: string; side: "BUY" | "SELL"; quantity: number;
  status: "REJECTED"; stage: string; codes: string[]; detail: string; trigger: string | null;
}
export interface RiskRow {
  client_id: string; display_name: string; risk_band: number; effective_band: number | null; ex_ante_vol: number;
  vol_budget: number | null; drawdown: number; drawdown_limit: number | null; de_risk: boolean;
  current_excursions: number; excursion_days: number; de_risk_days: number; class_weights: Record<string, number>;
}
export interface RiskData {
  clients: RiskRow[]; band_distribution: Record<string, number>;
  alerts_at_end_of_horizon: { client_id: string; kind: string; detail: string }[]; analysis: Analysis; allocation: Allocation;
}
export interface Rule { code: string; kind: string; description: string }
export interface ComplianceData {
  id: string; variant: Variant; verification: Verification; findings: Record<string, unknown>[]; audit_chain_valid: boolean;
  audit_first_bad_record: number | null; audit_records: number; audit_kind_counts: Record<string, number>;
  rejection_codes: Record<string, number>; verifier_note: string; rules: Rule[];
}
export interface AuditRow { seq: number; day: number; kind: string; agent: string; payload: Record<string, unknown>; hash: string; prev_hash: string }
export interface Comparison {
  id: string; note: string;
  variants: Record<string, { median: Perf; worst_client_max_drawdown: number | null; excursion_share: number;
    excursion_episode_days: { max: number }; annual_turnover: number | null; cost_drag_bps_per_year: number | null;
    fills: number; rejections: number; verification_ok: boolean; active_breaches: number }>;
}
export interface Meta {
  universe: { id: string; name: string; asset_class: string; risk_rating: number; max_weight: number; illiquid: boolean; international: boolean; tags: string[] }[];
  bands: Record<string, { vol_budget: number; drawdown_limit: number; min_cash_weight: number; max_illiquid_weight: number; max_instrument_risk: number; strategic: Record<string, number> }>;
  scenarios: string[]; variants: Variant[]; limits: { max_clients: number; max_horizon_days: number; min_horizon_days: number };
  rules: Rule[];
}

import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, request } from "../lib/api";
import { formatInr, formatPct } from "../lib/format";

afterEach(() => vi.restoreAllMocks());

const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

describe("api client", () => {
  it("surfaces the server's detail message", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ detail: "simulation is running" }, 409)));
    await expect(request("/api/x")).rejects.toMatchObject({ status: 409, message: "simulation is running" });
  });
  it("joins validation errors", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ detail: [{ msg: "a" }, { msg: "b" }] }, 422)));
    await expect(request("/api/x")).rejects.toThrow("a; b");
  });
  it("turns a network failure into a friendly ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("fetch failed"))));
    const e = (await request("/api/x").catch((x: unknown) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(0);
  });
});

describe("formatting", () => {
  it("formats rupees and percentages, and shows a dash for missing values", () => {
    expect(formatInr(10392138.9)).toBe("₹1.04 Cr");
    expect(formatInr(1234, false)).toBe("₹1,234");
    expect(formatInr(null)).toBe("—");
    expect(formatPct(0.0905)).toBe("9.05%");
    expect(formatPct(undefined)).toBe("—");
  });
});

const HEALTH = { status: "ok", engine: "apms", default_run: "completed" };
const RUN = { id: "default", status: "completed", params: { client_source: "sample", horizon_days: 504 }, created_at: 0, started_at: 0,
  finished_at: 1, elapsed_s: 1, error: null, variants: ["full_agent"], primary_variant: "full_agent", progress: null };
const VER = { ok: true, fills_checked: 10, intents: 11, approvals: 10, rejections: 1, active_breaches: 0, unsuitable_trades: 0,
  spoof_attempts_blocked: 0, findings_by_kind: {}, final_state_matches: true };
const RESULTS = {
  id: "default", variant: "full_agent", params: {}, rejection_codes: {}, agent_stats: {}, series: [{ day: 0, aum_inr: 100, stress: false, clients_in_excursion: 0, clients_in_de_risk: 0 }, { day: 1, aum_inr: 101, stress: false, clients_in_excursion: 0, clients_in_de_risk: 0 }],
  summary: { data: "SYNTHETIC", clients: 50, horizon_days: 504, aum_start_inr: 1e8, aum_end_inr: 1.1e8, net_flows_inr: 0, fills: 10, rejections: 1, audit_records: 99, audit_chain_valid: true, audit_first_bad_record: null, stress_days: 0, runtime_s: 1 },
  verification: VER, allocation: { by_asset_class_inr: { CASH: 1, EQUITY: 1 }, by_instrument_inr: {}, basis: "" },
  analysis: { median: { ann_return: 0.1, sharpe: 1, max_drawdown: 0.05 }, excursion_client_days: 0, excursion_share: 0 },
};

function route(overrides: Record<string, unknown> = {}) {
  return vi.fn((url: string) => {
    const path = url.split("?")[0];
    for (const [k, v] of Object.entries(overrides)) if (path.endsWith(k)) return json(v, v === null ? 500 : 200);
    if (path.endsWith("/api/health")) return json(HEALTH);
    if (path.endsWith("/api/simulations/default")) return json(RUN);
    if (path.endsWith("/results")) return json(RESULTS);
    if (path.endsWith("/risk")) return json({ band_distribution: { "1": 10 }, clients: [], alerts_at_end_of_horizon: [], analysis: RESULTS.analysis, allocation: RESULTS.allocation });
    if (path.endsWith("/transactions")) return json({ total: 0, page: 1, page_size: 8, items: [] });
    return json({ detail: "not mocked" }, 404);
  });
}

describe("app shell", () => {
  it("renders every nav destination and the synthetic-data badge", async () => {
    vi.stubGlobal("fetch", route());
    render(<MemoryRouter><App /></MemoryRouter>);
    for (const l of ["Overview", "Clients", "Simulation", "Risk", "Compliance", "Transactions", "Architecture"])
      expect(screen.getAllByRole("link", { name: l }).length).toBeGreaterThan(0);
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("API online")).toBeInTheDocument());
  });
  it("shows the API as offline instead of pretending to be connected", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("down"))));
    render(<MemoryRouter><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("API offline")).toBeInTheDocument());
  });
});

describe("overview", () => {
  it("shows values returned by the API, and 'Verified' only when the verifier says so", async () => {
    vi.stubGlobal("fetch", route());
    render(<MemoryRouter><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("Verified")).toBeInTheDocument());
    expect(screen.getByText("₹11.00 Cr")).toBeInTheDocument();
    expect(screen.getByText("50")).toBeInTheDocument();
  });
  it("shows FAILED (never a green tick) when the verifier reports a breach", async () => {
    vi.stubGlobal("fetch", route({ "/results": { ...RESULTS, verification: { ...VER, ok: false, active_breaches: 3 } } }));
    render(<MemoryRouter><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("FAILED")).toBeInTheDocument());
    expect(screen.queryByText("Verified")).not.toBeInTheDocument();
  });
  it("shows a waiting state while the run is still computing, not fake numbers", async () => {
    vi.stubGlobal("fetch", route({ "/api/simulations/default": { ...RUN, status: "running", elapsed_s: 4 } }));
    render(<MemoryRouter><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/engine is simulating/i)).toBeInTheDocument());
    expect(screen.queryByText("Verified")).not.toBeInTheDocument();
  });
  it("shows the server's error when the run failed", async () => {
    vi.stubGlobal("fetch", route({ "/api/simulations/default": { ...RUN, status: "failed", error: "ValueError: boom" } }));
    render(<MemoryRouter><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/ValueError: boom/)).toBeInTheDocument());
  });
});

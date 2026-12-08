import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

afterEach(() => vi.restoreAllMocks());
const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const RUN = { id: "default", status: "completed", params: { client_source: "sample", horizon_days: 504 }, created_at: 0, started_at: 0,
  finished_at: 1, elapsed_s: 1, error: null, variants: ["full_agent"], primary_variant: "full_agent", progress: null };
const CLIENT = { client_id: "C001", display_name: "Synthetic Client 01", risk_band: 1, effective_band: 1, horizon_years: 10, initial_capital_inr: 1e7,
  monthly_flow_inr: 0, final_nav_inr: 1.1e7, fills: 5, rejections: 0, de_risk_days: 0, excursion_days: 0, current_excursions: 0, frozen: false,
  ann_return: 0.05, ann_vol: 0.02, sharpe: 0.5, max_drawdown: 0.02 };
const META = { universe: [], bands: {}, scenarios: ["base", "crisis"], variants: ["buy_and_hold", "calendar_only", "full_agent"],
  limits: { max_clients: 100, max_horizon_days: 504, min_horizon_days: 21 }, rules: [] };

function net(extra: (path: string, init?: RequestInit) => Response | Promise<Response> | undefined) {
  return vi.fn((url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    const r = extra(url, init);
    if (r) return Promise.resolve(r);
    if (path.endsWith("/api/health")) return json({ status: "ok", engine: "apms", default_run: "completed" });
    if (path.endsWith("/api/simulations/default")) return json(RUN);
    if (path.endsWith("/api/meta")) return json(META);
    if (path.endsWith("/api/simulations")) return json([RUN]);
    if (path.endsWith("/api/benchmarks")) return json({ detail: "nope" }, 404);
    if (path.endsWith("/clients")) return json({ total: 1, page: 1, page_size: 15, items: [CLIENT] });
    return json({ detail: "not mocked" }, 404);
  });
}

describe("clients page", () => {
  it("lists API clients and sends search / band filters to the API", async () => {
    const f = net(() => undefined);
    vi.stubGlobal("fetch", f);
    render(<MemoryRouter initialEntries={["/clients"]}><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("Synthetic Client 01")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Search clients"), { target: { value: "C00" } });
    fireEvent.change(screen.getByLabelText("Filter by risk band"), { target: { value: "3" } });
    await waitFor(() => {
      const urls = f.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.includes("/clients?") && u.includes("q=C00") && u.includes("band=3"))).toBe(true);
    });
  });
  it("shows an empty state when no client matches", async () => {
    vi.stubGlobal("fetch", net((u) => (u.includes("/clients?") ? new Response(JSON.stringify({ total: 0, page: 1, page_size: 15, items: [] }), { status: 200 }) : undefined)));
    render(<MemoryRouter initialEntries={["/clients"]}><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("No clients match these filters.")).toBeInTheDocument());
  });
  it("shows an error with a retry button when the API fails", async () => {
    vi.stubGlobal("fetch", net((u) => (u.includes("/clients?") ? new Response(JSON.stringify({ detail: "kaboom" }), { status: 500 }) : undefined)));
    render(<MemoryRouter initialEntries={["/clients"]}><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("kaboom")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});

describe("simulation center", () => {
  it("posts exactly the chosen parameters to the API", async () => {
    let body: Record<string, unknown> | null = null;
    const f = net((u, init) => {
      if (u.endsWith("/api/simulations") && init?.method === "POST") {
        body = JSON.parse(String(init.body));
        return new Response(JSON.stringify({ ...RUN, id: "abc123", status: "queued", started_at: null, elapsed_s: null }), { status: 202 });
      }
    });
    vi.stubGlobal("fetch", f);
    render(<MemoryRouter initialEntries={["/simulation"]}><App /></MemoryRouter>);
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByText("Start a simulation")).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Clients"), "generated");
    await user.selectOptions(screen.getByLabelText("Stress scenario"), "crisis");
    await user.click(screen.getByLabelText("Buy & hold"));
    await user.click(screen.getByRole("button", { name: /run simulation/i }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({ market_seed: 42, client_source: "generated", n_clients: 50, client_seed: 7, horizon_days: 504,
      scenario: "crisis", variants: ["full_agent", "buy_and_hold"] });
  });
  it("shows the API's validation message when a run is refused", async () => {
    vi.stubGlobal("fetch", net((u, init) => (u.endsWith("/api/simulations") && init?.method === "POST"
      ? new Response(JSON.stringify({ detail: [{ msg: "horizon too long" }] }), { status: 422 }) : undefined)));
    render(<MemoryRouter initialEntries={["/simulation"]}><App /></MemoryRouter>);
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByText("Start a simulation")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /run simulation/i }));
    await waitFor(() => expect(screen.getAllByRole("alert").some((a) => a.textContent?.includes("horizon too long"))).toBe(true));
  });
  it("says so when the saved benchmark file is unavailable (no invented numbers)", async () => {
    vi.stubGlobal("fetch", net(() => undefined));
    render(<MemoryRouter initialEntries={["/simulation"]}><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/Benchmark file not available/)).toBeInTheDocument());
  });
});

describe("transactions page", () => {
  it("switching Executed -> Rejected never renders fills with rejection columns (regression)", async () => {
    const fill = { seq: 0, day: 1, client_id: "C001", instrument_id: "X", instrument_name: "Synthetic X", side: "BUY", quantity: 1, price: 1, notional_inr: 100,
      cost_inr: 1, status: "EXECUTED", intent_id: "i", approval_id: "abcdefghijklmnop", trigger: "initial", compliance: "ok" };
    const rej = { seq: 0, day: 2, client_id: "C002", instrument_id: "Y", side: "SELL", quantity: 1, status: "REJECTED", stage: "compliance", codes: ["R06_CASH"], detail: "no cash", trigger: null };
    vi.stubGlobal("fetch", net((u) => {
      if (!u.includes("/transactions?")) return undefined;
      const rejected = u.includes("kind=rejections");
      return new Response(JSON.stringify({ total: 1, page: 1, page_size: 20, items: [rejected ? rej : fill] }), { status: 200 });
    }));
    render(<MemoryRouter initialEntries={["/transactions"]}><App /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("Synthetic X")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("tab", { name: "Rejected" }));
    await waitFor(() => expect(screen.getByText("R06_CASH")).toBeInTheDocument());
    expect(screen.getByText("no cash")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Executed" }));
    await waitFor(() => expect(screen.getByText("Synthetic X")).toBeInTheDocument());
  });
});

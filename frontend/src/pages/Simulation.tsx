import { Play } from "lucide-react";
import { useState, type FormEvent } from "react";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { useRunSelection } from "../components/run/RunContext";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, inputCls } from "../components/ui/DataTable";
import { ErrorState, Spinner } from "../components/ui/States";
import { StatCard } from "../components/ui/StatCard";
import { AumChart } from "../components/charts/charts";
import { useApi } from "../hooks/useApi";
import { ApiError, api, type SimulationStatus } from "../lib/api";
import { formatInr, formatInt, formatNum, formatPct } from "../lib/format";
import { VARIANT_LABEL, type Comparison, type Meta, type Results, type Variant } from "../lib/types";

function RunForm({ meta, onStarted }: { meta: Meta; onStarted: (r: SimulationStatus) => void }) {
  const [f, setF] = useState({ market_seed: 42, client_seed: 7, client_source: "sample", n_clients: 50, horizon_days: 504, scenario: "" });
  const [variants, setVariants] = useState<Variant[]>(["full_agent"]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const num = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: Number(e.target.value) });
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      const body = { market_seed: f.market_seed, client_source: f.client_source, horizon_days: f.horizon_days, variants,
        ...(f.client_source === "generated" ? { n_clients: f.n_clients, client_seed: f.client_seed } : {}), ...(f.scenario ? { scenario: f.scenario } : {}) };
      onStarted(await api.startRun(body));
    } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  const field = "flex flex-col gap-1.5 text-xs text-muted";
  return (
    <Card title="Start a simulation" subtitle="Runs the real multi-agent engine on synthetic data. Each strategy takes roughly 10 seconds.">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <label className={field}>Market seed<input type="number" min={0} className={inputCls} value={f.market_seed} onChange={num("market_seed")} /></label>
        <label className={field}>Clients
          <select className={inputCls} value={f.client_source} onChange={(e) => setF({ ...f, client_source: e.target.value })}>
            <option value="sample">The 50-client sample book</option><option value="generated">Generate new clients</option>
          </select></label>
        <label className={field}>Horizon (trading days)<input type="number" min={meta.limits.min_horizon_days} max={meta.limits.max_horizon_days} className={inputCls} value={f.horizon_days} onChange={num("horizon_days")} /></label>
        {f.client_source === "generated" && (<>
          <label className={field}>Number of clients<input type="number" min={1} max={meta.limits.max_clients} className={inputCls} value={f.n_clients} onChange={num("n_clients")} /></label>
          <label className={field}>Client seed<input type="number" min={0} className={inputCls} value={f.client_seed} onChange={num("client_seed")} /></label>
        </>)}
        <label className={field}>Stress scenario
          <select className={inputCls} value={f.scenario} onChange={(e) => setF({ ...f, scenario: e.target.value })}>
            <option value="">None (plain market)</option>{meta.scenarios.map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
          </select></label>
        <fieldset className="sm:col-span-2 lg:col-span-3"><legend className="mb-1.5 text-xs text-muted">Strategies to run (compare several against the same market)</legend>
          <div className="flex flex-wrap gap-4">{meta.variants.map((v) => (
            <label key={v} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={variants.includes(v)} onChange={(e) => setVariants(e.target.checked ? [...variants, v] : variants.filter((x) => x !== v))} />
              {VARIANT_LABEL[v]}</label>))}</div></fieldset>
        <div className="flex items-center gap-3 sm:col-span-2 lg:col-span-3">
          <button className="btn btn-primary" disabled={busy || !variants.length}><Play className="h-4 w-4" aria-hidden /> {busy ? "Starting…" : "Run simulation"}</button>
          {err && <span role="alert" className="text-xs text-bad">{err}</span>}
        </div>
      </form>
    </Card>
  );
}

const tone = (s: string) => (s === "completed" ? "ok" : s === "failed" ? "bad" : s === "running" ? "brand" : "neutral");

function History({ onView }: { onView: (id: string) => void }) {
  const st = useApi((s) => api.runs(s), [], 3000);
  return (
    <Card title="Runs on this server" subtitle="Held in memory; older runs are discarded automatically.">
      <div className="-m-5">
        {st.loading && !st.data ? <Spinner /> : st.error && !st.data ? <ErrorState error={st.error} onRetry={st.refetch} /> : (
          <DataTable rows={st.data ?? []} rowKey={(r) => r.id} cols={[
            { key: "i", header: "Run", render: (r) => <span className="font-medium">{r.id === "default" ? "sample evaluation" : r.id}</span> },
            { key: "s", header: "Status", render: (r) => <Badge tone={tone(r.status)} dot>{r.status}</Badge> },
            { key: "p", header: "Parameters", render: (r) => <span className="text-xs text-muted">{r.params.client_source === "sample" ? "50 sample" : `${r.params.n_clients} gen.`} · {String(r.params.horizon_days)}d · seed {String(r.params.market_seed)}{r.params.scenario ? ` · ${r.params.scenario}` : ""} · {r.variants.map((v) => VARIANT_LABEL[v as Variant]).join(", ")}</span> },
            { key: "e", header: "Elapsed", render: (r) => (r.elapsed_s === null ? "—" : `${r.elapsed_s.toFixed(1)} s`), align: "right" },
            { key: "a", header: "", render: (r) => <button className="btn !px-2.5 !py-1 text-xs" disabled={r.status !== "completed"} onClick={() => onView(r.id)}>View</button> },
          ]} />
        )}
      </div>
    </Card>
  );
}

function Compare({ runId, variant }: { runId: string; variant: Variant }) {
  const st = useRunData<Comparison>(runId, variant, "comparison");
  return (
    <DataBoundary state={st}>
      {(c) => {
        const names = Object.keys(c.variants);
        const rows: [string, (k: string) => string][] = [
          ["Sharpe (median client)", (k) => formatNum(c.variants[k].median.sharpe)],
          ["Annualised return", (k) => formatPct(c.variants[k].median.ann_return)],
          ["Max drawdown (median client)", (k) => formatPct(c.variants[k].median.max_drawdown)],
          ["Max drawdown (worst client)", (k) => formatPct(c.variants[k].worst_client_max_drawdown)],
          ["Client-days in passive excursion", (k) => formatPct(c.variants[k].excursion_share)],
          ["Longest excursion (days)", (k) => formatInt(c.variants[k].excursion_episode_days.max)],
          ["Annual turnover (× AUM)", (k) => formatNum(c.variants[k].annual_turnover)],
          ["Cost drag (bp / year)", (k) => formatNum(c.variants[k].cost_drag_bps_per_year)],
          ["Trades executed / rejected", (k) => `${formatInt(c.variants[k].fills)} / ${formatInt(c.variants[k].rejections)}`],
          ["Verifier: active breaches", (k) => (c.variants[k].verification_ok ? String(c.variants[k].active_breaches) : "verification failed")],
        ];
        return (
          <Card title="Strategy comparison" subtitle={c.note}>
            <div className="-m-5"><DataTable rows={rows} rowKey={(r) => r[0]} cols={[
              { key: "m", header: "Metric", render: (r) => r[0] },
              ...names.map((n) => ({ key: n, header: VARIANT_LABEL[n as Variant], render: (r: (typeof rows)[number]) => r[1](n), align: "right" as const })),
            ]} /></div>
          </Card>
        );
      }}
    </DataBoundary>
  );
}

function Detail({ runId, variant, multi }: { runId: string; variant: Variant; multi: boolean }) {
  const st = useRunData<Results>(runId, variant, "results");
  return (
    <DataBoundary state={st}>
      {(r) => (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard label="AUM start → end" value={formatInr(r.summary.aum_end_inr)} hint={`from ${formatInr(r.summary.aum_start_inr)}`} />
            <StatCard label="Trades / rejections" value={`${formatInt(r.summary.fills)} / ${formatInt(r.summary.rejections)}`} />
            <StatCard label="Engine runtime" value={`${r.summary.runtime_s.toFixed(1)} s`} hint={`${r.summary.stress_days} stress-regime days`} />
            <StatCard label="Verifier" tone={r.verification.ok ? "ok" : "bad"} value={r.verification.ok ? "OK" : "FAILED"} hint={`${r.verification.active_breaches} active breaches · ${r.verification.unsuitable_trades} unsuitable`} />
          </div>
          <Card title="AUM over the horizon" subtitle="Shaded bands are stress-regime days"><AumChart series={r.series} /></Card>
          {multi && <Compare runId={runId} variant={variant} />}
          <Card title="Logs & exceptions" subtitle="What the agents and the verifier recorded during this run">
            <div className="grid gap-6 lg:grid-cols-2 text-sm">
              <div>
                <div className="label mb-2">Rejections by reason code</div>
                {Object.keys(r.rejection_codes).length ? <ul className="space-y-1">{Object.entries(r.rejection_codes).sort((a, b) => b[1] - a[1]).map(([k, v]) => <li key={k} className="flex justify-between"><code className="text-xs">{k}</code><span className="num">{formatInt(v)}</span></li>)}</ul> : <p className="text-muted">No rejections.</p>}
                <div className="label mb-2 mt-5">Verifier findings</div>
                {Object.keys(r.verification.findings_by_kind).length ? <ul className="space-y-1">{Object.entries(r.verification.findings_by_kind).map(([k, v]) => <li key={k} className="flex justify-between text-bad"><code className="text-xs">{k}</code><span className="num">{v}</span></li>)}</ul> : <p className="text-muted">None — the independent verifier found no violations.</p>}
                <p className="mt-3 text-xs text-muted">Spoofed messages blocked by the bus: <b>{r.verification.spoof_attempts_blocked}</b> · days with invalid prices: <b>{r.analysis.days_with_invalid_prices}</b></p>
              </div>
              <details className="rounded-lg border border-line bg-raised/40 p-3">
                <summary className="cursor-pointer text-xs font-medium text-muted">Per-agent statistics (raw engine output)</summary>
                <pre className="mt-2 max-h-72 overflow-auto text-[11px] leading-relaxed text-muted">{JSON.stringify(r.agent_stats, null, 2)}</pre>
              </details>
            </div>
          </Card>
        </div>
      )}
    </DataBoundary>
  );
}

function Benchmarks() {
  const st = useApi((s) => api.benchmarks(s), []);
  return (
    <Card title="Measured multi-seed benchmark" subtitle="10 out-of-sample market/client seeds × 3 strategies, produced earlier by `python -m apms benchmark` and served as saved (not recomputed here).">
      {st.loading ? <Spinner /> : st.error || !st.data ? <p className="text-sm text-muted">Benchmark file not available on this server.</p> : (() => {
        const s = st.data.oos_variants.summary as Record<string, Record<string, { mean: number; std: number }>>;
        const names = Object.keys(s) as Variant[];
        const rows: [string, string, "pct" | "num"][] = [["median.sharpe", "Sharpe (median client)", "num"], ["median.ann_return", "Annualised return", "pct"], ["median.max_drawdown", "Max drawdown (median)", "pct"], ["worst_client_max_drawdown", "Max drawdown (worst client)", "pct"], ["excursion_share", "Client-days in passive excursion", "pct"], ["annual_turnover", "Annual turnover (× AUM)", "num"], ["cost_drag_bps_per_year", "Cost drag (bp/yr)", "num"]];
        const fmt = (x: { mean: number; std: number }, k: "pct" | "num") => (k === "pct" ? `${formatPct(x.mean)} ± ${formatPct(x.std)}` : `${formatNum(x.mean)} ± ${formatNum(x.std)}`);
        const m = st.data.meta;
        return (<>
          <div className="-m-5 mb-0"><DataTable rows={rows} rowKey={(r) => r[0]} cols={[{ key: "m", header: "Metric (mean ± std across seeds)", render: (r) => r[1] },
            ...names.map((n) => ({ key: n, header: VARIANT_LABEL[n] ?? n, render: (r: (typeof rows)[number]) => fmt(s[n][r[0]], r[2]), align: "right" as const }))]} /></div>
          <p className="mt-6 text-xs text-muted">Environment: Python {m.python}, numpy {m.numpy}, {m.cpu}; generated {m.generated}. Full agent vs buy & hold Sharpe is higher on 10/10 seeds; versus calendar-only the difference is not statistically significant — its reliable benefit is risk control (fewer and shorter limit excursions).</p>
        </>);
      })()}
    </Card>
  );
}

export function Simulation() {
  const { runId, select } = useRunSelection();
  const meta = useApi((s) => api.meta(s), []);
  const [started, setStarted] = useState<string | null>(null);
  const viewId = started ?? runId;
  return (
    <div className="space-y-6">
      {meta.loading ? <Spinner /> : meta.error || !meta.data ? <Card><ErrorState error={meta.error ?? new Error("no meta")} onRetry={meta.refetch} /></Card>
        : <RunForm meta={meta.data} onStarted={(r) => { setStarted(r.id); select(r.id); }} />}
      <History onView={(id) => { setStarted(id); select(id); }} />
      <RunGate>{(run, variant) => (<>
        <div className="flex items-center gap-2 text-xs text-muted">Showing results of <Badge tone="brand">{viewId === "default" ? "sample evaluation" : viewId}</Badge><span>— all other pages now read this run.</span></div>
        <Detail runId={run.id} variant={variant} multi={run.variants.length > 1} />
      </>)}</RunGate>
      <Benchmarks />
    </div>
  );
}

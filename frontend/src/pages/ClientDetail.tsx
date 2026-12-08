import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ClassDonut, PathChart } from "../components/charts/charts";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable } from "../components/ui/DataTable";
import { StatCard } from "../components/ui/StatCard";
import { CLASS_LABEL, mergeClasses } from "../lib/classes";
import { formatInr, formatNum, formatPct } from "../lib/format";
import type { ClientDetail as CD, Variant } from "../lib/types";

function Body({ runId, variant, cid }: { runId: string; variant: Variant; cid: string }) {
  const state = useRunData<CD>(runId, variant, `clients/${cid}`);
  return (
    <DataBoundary state={state}>
      {(c) => {
        const p = c.policy; const perf = c.performance;
        const nav = c.series.nav_inr.map((v, i) => ({ day: i, v }));
        const dd = c.series.drawdown.map((v, i) => ({ day: i + 1, v }));
        const vol = c.series.ex_ante_vol.map((v, i) => ({ day: i + 1, v }));
        const r = c.restrictions;
        const restr = [r.no_international && "No international", r.no_illiquid && "No illiquid", ...r.exclude_tags.map((t) => `Excludes tag: ${t}`), ...r.exclude_ids.map((t) => `Excludes: ${t}`)].filter(Boolean) as string[];
        return (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-3">
              <Link to="/clients" className="btn !px-2.5 !py-1.5"><ArrowLeft className="h-4 w-4" /> Clients</Link>
              <h2 className="text-lg font-semibold">{c.client_id} · {c.display_name}</h2>
              <Badge tone="brand">Band {c.risk_band}{c.effective_band && c.effective_band !== c.risk_band ? ` → effective ${c.effective_band}` : ""}</Badge>
              {c.suitability.frozen && <Badge tone="bad">Frozen: {c.suitability.frozen_reason}</Badge>}
              {c.current_de_risk && <Badge tone="bad">DE_RISK</Badge>}
            </div>
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Final NAV" value={formatInr(c.final_nav_inr)} hint={`Initial ${formatInr(c.initial_capital_inr)} · monthly flow ${formatInr(c.monthly_flow_inr)}`} />
              <StatCard label="Annualised return" value={formatPct(perf?.ann_return)} hint={`Vol ${formatPct(perf?.ann_vol)} · Sharpe ${formatNum(perf?.sharpe)}`} />
              <StatCard label="Max drawdown" value={formatPct(perf?.max_drawdown)} hint={p ? `Band limit ${formatPct(p.drawdown_limit, 0)}` : undefined} />
              <StatCard label="Trades / rejections" value={`${c.fills} / ${c.rejections}`} hint={`${c.excursion_days} excursion days · ${c.de_risk_days} de-risk days`} />
            </div>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="xl:col-span-2" title="Portfolio value (NAV)"><PathChart data={nav} kind="inr" /></Card>
              <Card title="Allocation (final)" subtitle="Holdings plus cash"><ClassDonut data={mergeClasses(c.class_weights)} /></Card>
            </div>
            <div className="grid gap-6 xl:grid-cols-2">
              <Card title="Drawdown" subtitle="Flow-adjusted; the red line is this client's limit (exceeding it triggers DE_RISK)">
                <PathChart data={dd} kind="pct" limit={p?.drawdown_limit} />
              </Card>
              <Card title="Ex-ante volatility" subtitle="EWMA risk-model estimate; the red line is the volatility budget">
                <PathChart data={vol} kind="pct" limit={p?.vol_budget} />
              </Card>
            </div>
            <Card title="Holdings" subtitle={`Cash ${formatInr(c.cash_inr, false)}${c.pending_withdrawal_inr ? ` · pending withdrawal ${formatInr(c.pending_withdrawal_inr, false)}` : ""}`}>
              <div className="-m-5">
                <DataTable rows={c.holdings} rowKey={(h) => h.instrument_id} empty="No positions held (all cash)." cols={[
                  { key: "n", header: "Instrument", render: (h) => <div><div className="font-medium">{h.name}</div><div className="text-xs text-muted">{h.instrument_id}</div></div> },
                  { key: "a", header: "Class", render: (h) => CLASS_LABEL[h.asset_class] ?? h.asset_class },
                  { key: "q", header: "Quantity", render: (h) => formatNum(h.quantity, 2), align: "right" },
                  { key: "p", header: "Price", render: (h) => formatNum(h.price), align: "right" },
                  { key: "v", header: "Value", render: (h) => formatInr(h.value_inr), align: "right" },
                  { key: "w", header: "Weight", render: (h) => formatPct(h.weight, 1), align: "right" },
                ]} />
              </div>
            </Card>
            <div className="grid gap-6 xl:grid-cols-2">
              <Card title="Suitability & investment policy" subtitle="Derived by the Suitability agent from this client's profile">
                {p ? (
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
                    {[["Volatility budget", formatPct(p.vol_budget, 1)], ["Volatility target", formatPct(p.vol_target, 1)],
                      ["Drawdown limit", formatPct(p.drawdown_limit, 0)], ["Minimum cash", formatPct(p.min_cash_weight, 1)],
                      ["Cash buffer", formatInr(p.min_cash_buffer_inr)], ["Max illiquid", formatPct(p.max_illiquid_weight, 1)],
                      ["Horizon", `${c.horizon_years.toFixed(1)} years`], ["Permitted instruments", `${p.permitted.length}`]].map(([k, v]) => (
                      <div key={k}><dt className="label">{k}</dt><dd className="num mt-0.5">{v}</dd></div>
                    ))}
                  </dl>
                ) : <p className="text-sm text-muted">No policy: this account was frozen as infeasible.</p>}
                <div className="mt-4">
                  <div className="label mb-1.5">Client restrictions</div>
                  {restr.length ? <div className="flex flex-wrap gap-1.5">{restr.map((t) => <Badge key={t}>{t}</Badge>)}</div> : <span className="text-xs text-muted">None</span>}
                </div>
                {p && <div className="mt-4"><div className="label mb-1.5">Asset-class maximums</div>
                  <div className="flex flex-wrap gap-1.5">{Object.entries(p.class_max).map(([k, v]) => <Badge key={k}>{CLASS_LABEL[k] ?? k} ≤ {formatPct(v, 0)}</Badge>)}</div></div>}
              </Card>
              <Card title="Instruments this client may NOT buy" subtitle="Compliance rejects any BUY of these (rule R04)">
                {c.suitability.excluded?.length ? (
                  <ul className="space-y-2 text-sm">
                    {c.suitability.excluded.map((e) => <li key={e.instrument_id} className="flex justify-between gap-4"><span className="font-medium">{e.instrument_id}</span><span className="text-right text-xs text-muted">{e.reason}</span></li>)}
                  </ul>
                ) : <p className="text-sm text-muted">Every instrument in the universe is permitted for this client.</p>}
              </Card>
            </div>
          </div>
        );
      }}
    </DataBoundary>
  );
}
export function ClientDetailPage() {
  const { clientId = "" } = useParams();
  return <RunGate>{(run, v) => <Body runId={run.id} variant={v} cid={clientId} />}</RunGate>;
}

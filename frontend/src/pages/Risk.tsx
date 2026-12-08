import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { BarsChart, ClassDonut, CountsChart } from "../components/charts/charts";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable } from "../components/ui/DataTable";
import { StatCard } from "../components/ui/StatCard";
import { mergeClasses } from "../lib/classes";
import { formatInt, formatPct } from "../lib/format";
import type { Results, RiskData, RiskRow, Variant } from "../lib/types";

function Body({ runId, variant }: { runId: string; variant: Variant }) {
  const st = useRunData<RiskData>(runId, variant, "risk");
  const res = useRunData<Results>(runId, variant, "results");
  const [sort, setSort] = useState("vol_use"); const [desc, setDesc] = useState(true);
  return (
    <DataBoundary state={st}>
      {(d) => {
        const a = d.analysis;
        // NB: no hooks here — this is a render callback of DataBoundary.
        const rows = d.clients.map((r) => ({ ...r, vol_use: r.vol_budget ? r.ex_ante_vol / r.vol_budget : 0, dd_use: r.drawdown_limit ? r.drawdown / r.drawdown_limit : 0,
          excursion_days: r.excursion_days, de_risk_days: r.de_risk_days }));
        const key = sort as "vol_use" | "dd_use" | "excursion_days" | "de_risk_days";
        rows.sort((p, q) => (p[key] - q[key]) * (desc ? -1 : 1));
        const inst = Object.entries(d.allocation.by_instrument_inr).sort((p, q) => q[1] - p[1]);
        const total = inst.reduce((s, [, v]) => s + v, 0);
        const onSort = (k: string) => { if (k === sort) setDesc(!desc); else { setSort(k); setDesc(true); } };
        type Row = RiskRow & { vol_use: number; dd_use: number };
        return (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Within volatility budget" value={formatPct(a.realised_vol_within_budget_frac, 0)} hint="Share of clients whose realised volatility stayed under their band budget" />
              <StatCard label="Passive-excursion client-days" value={formatPct(a.excursion_share)} hint={`${formatInt(a.excursion_client_days)} days · ${a.excursion_episodes} episodes · longest ${a.excursion_episode_days.max} d`} />
              <StatCard label="DE_RISK client-days" value={formatInt(a.derisk_client_days)} hint={`${a.clients_ever_derisk} clients ever entered DE_RISK`} />
              <StatCard label="Worst client drawdown" value={formatPct(a.worst_client_max_drawdown)} hint="A drawdown limit triggers de-risking; it is not a hard loss cap" />
            </div>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card title="Asset exposure by instrument" subtitle="Share of final AUM" className="xl:col-span-2">
                <BarsChart horizontal height={300} data={inst.map(([k, v]) => ({ name: k, value: Number(((v / total) * 100).toFixed(2)) }))} />
                <p className="mt-1 text-xs text-muted">Values are % of total holdings value.</p>
              </Card>
              <Card title="Exposure by asset class"><ClassDonut data={mergeClasses(d.allocation.by_asset_class_inr)} money /></Card>
            </div>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card title="Risk-band distribution"><BarsChart data={Object.entries(d.band_distribution).sort().map(([k, v]) => ({ name: `Band ${k}`, value: v }))} /></Card>
              <Card className="xl:col-span-2" title="Constraint monitoring over time" subtitle="Clients in passive excursion / DE_RISK each day">
                <DataBoundary state={res}>{(r) => <CountsChart series={r.series} />}</DataBoundary>
              </Card>
            </div>
            <Card title="Risk alerts at end of horizon" subtitle="Limits crossed by price drift on the final day, and accounts in DE_RISK">
              {d.alerts_at_end_of_horizon.length ? (
                <ul className="space-y-2 text-sm">{d.alerts_at_end_of_horizon.map((x, i) => (
                  <li key={i} className="flex items-center gap-3"><AlertTriangle className="h-4 w-4 text-warn" aria-hidden />
                    <Link to={`/clients/${x.client_id}`} className="font-medium hover:underline">{x.client_id}</Link><Badge tone={x.kind === "DE_RISK" ? "bad" : "warn"}>{x.kind}</Badge><span className="text-muted">{x.detail}</span></li>))}</ul>
              ) : <p className="text-sm text-muted">No client has an open excursion or DE_RISK flag on the final day.</p>}
            </Card>
            <Card title="Client-level risk" subtitle="Ex-ante volatility vs budget and drawdown vs limit on the final day. Click a column to sort.">
              <div className="-m-5"><DataTable<Row> rows={rows as Row[]} rowKey={(r) => r.client_id} sort={sort} desc={desc} onSort={onSort} cols={[
                { key: "c", header: "Client", render: (r) => <Link to={`/clients/${r.client_id}`} className="font-medium hover:underline">{r.client_id}</Link> },
                { key: "b", header: "Band", render: (r) => r.risk_band, align: "right" },
                { key: "v", header: "Ex-ante vol", render: (r) => formatPct(r.ex_ante_vol, 1), align: "right" },
                { key: "vb", header: "Budget", render: (r) => formatPct(r.vol_budget, 1), align: "right" },
                { key: "vu", header: "Budget used", sortKey: "vol_use", render: (r) => <Badge tone={r.vol_use > 1 ? "bad" : r.vol_use > 0.85 ? "warn" : "ok"}>{formatPct(r.vol_use, 0)}</Badge>, align: "right" },
                { key: "d", header: "Drawdown", render: (r) => formatPct(r.drawdown, 1), align: "right" },
                { key: "dl", header: "Limit", render: (r) => formatPct(r.drawdown_limit, 0), align: "right" },
                { key: "du", header: "Limit used", sortKey: "dd_use", render: (r) => formatPct(r.dd_use, 0), align: "right" },
                { key: "x", header: "Excursion days", sortKey: "excursion_days", render: (r) => r.excursion_days, align: "right" },
                { key: "r", header: "De-risk days", sortKey: "de_risk_days", render: (r) => r.de_risk_days, align: "right" },
              ]} /></div>
            </Card>
          </div>
        );
      }}
    </DataBoundary>
  );
}
export function Risk() { return <RunGate>{(run, v) => <Body runId={run.id} variant={v} />}</RunGate>; }

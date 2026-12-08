import { Activity, Banknote, ReceiptText, ShieldCheck, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { BarsChart, AumChart, ClassDonut, CountsChart } from "../components/charts/charts";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable } from "../components/ui/DataTable";
import { StatCard } from "../components/ui/StatCard";
import { mergeClasses } from "../lib/classes";
import { formatInr, formatInt, formatNum, formatPct } from "../lib/format";
import type { Fill, Page, Results, RiskData } from "../lib/types";

function Recent({ runId, variant, total }: { runId: string; variant: Results["variant"]; total: number }) {
  const size = 8;
  const last = Math.max(1, Math.ceil(total / size));
  // The newest 8 fills straddle the last two pages unless total is a multiple of 8, so read both.
  const a = useRunData<Page<Fill>>(runId, variant, "transactions", { page: last, page_size: size });
  const b = useRunData<Page<Fill>>(runId, variant, "transactions", { page: Math.max(1, last - 1), page_size: size });
  const state = { ...a, data: a.data && b.data ? { ...a.data, items: (last > 1 ? [...b.data.items, ...a.data.items] : a.data.items).slice(-size) } : null,
    loading: a.loading || b.loading, error: a.error ?? b.error };
  return (
    <DataBoundary state={state}>
      {(d) => (
        <div className="-m-5">
          <DataTable rows={[...d.items].reverse()} rowKey={(r) => String(r.seq)} cols={[
            { key: "d", header: "Day", render: (r) => r.day, align: "right" },
            { key: "c", header: "Client", render: (r) => r.client_id },
            { key: "s", header: "Side", render: (r) => <Badge tone={r.side === "BUY" ? "ok" : "warn"}>{r.side}</Badge> },
            { key: "i", header: "Instrument", render: (r) => r.instrument_name.replace("Synthetic ", "") },
            { key: "n", header: "Amount", render: (r) => formatInr(r.notional_inr), align: "right" },
          ]} />
        </div>
      )}
    </DataBoundary>
  );
}

function Body({ runId, variant }: { runId: string; variant: Results["variant"] }) {
  const res = useRunData<Results>(runId, variant, "results");
  const risk = useRunData<RiskData>(runId, variant, "risk");
  return (
    <DataBoundary state={res}>
      {(r) => {
        const v = r.verification;
        const clean = v.ok && v.active_breaches === 0 && v.unsuitable_trades === 0;
        const m = r.analysis.median;
        return (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-5">
              <StatCard icon={Banknote} label="AUM (end of horizon)" value={formatInr(r.summary.aum_end_inr)}
                hint={`Start ${formatInr(r.summary.aum_start_inr)} · net client flows ${formatInr(r.summary.net_flows_inr)}`} />
              <StatCard icon={Users} label="Client accounts" value={formatInt(r.summary.clients)} hint={`${r.summary.horizon_days}-day horizon`} />
              <StatCard icon={Activity} label="Median client return" value={formatPct(m.ann_return)}
                hint={`Annualised, time-weighted · Sharpe ${formatNum(m.sharpe)} · max DD ${formatPct(m.max_drawdown)}`} />
              <StatCard icon={ReceiptText} label="Executed trades" value={formatInt(r.summary.fills)} hint={`${formatInt(r.summary.rejections)} orders rejected by Compliance`} />
              <StatCard icon={ShieldCheck} label="Independent verification" tone={clean ? "ok" : "bad"} value={clean ? "Verified" : "FAILED"}
                hint={`${v.active_breaches} active breaches · ${v.unsuitable_trades} unsuitable trades`} />
            </div>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="xl:col-span-2" title="Total assets under management" subtitle="Daily AUM across all accounts, including client contributions and withdrawals. Shaded bands are stress-regime days.">
                <AumChart series={r.series} />
              </Card>
              <Card title="Asset allocation" subtitle="Final-day holdings, all accounts">
                <ClassDonut data={mergeClasses(r.allocation.by_asset_class_inr)} money />
              </Card>
            </div>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card title="Risk-band distribution" subtitle="Clients per requested risk band (1 = conservative … 5 = aggressive)">
                <DataBoundary state={risk}>
                  {(d) => <BarsChart data={Object.entries(d.band_distribution).sort().map(([k, v]) => ({ name: `Band ${k}`, value: v }))} />}
                </DataBoundary>
              </Card>
              <Card className="xl:col-span-2" title="Limit pressure over time" subtitle="Clients whose limit was crossed by price drift (passive excursion) and clients in DE_RISK mode">
                <CountsChart series={r.series} />
              </Card>
            </div>
            <div className="grid gap-6 xl:grid-cols-2">
              <Card title="Recent execution activity" subtitle="Latest fills of the run" action={<Link className="text-xs text-brand hover:underline" to="/transactions">All transactions →</Link>}>
                <Recent runId={runId} variant={variant} total={r.summary.fills} />
              </Card>
              <Card title="Compliance summary" action={<Link className="text-xs text-brand hover:underline" to="/compliance">Details →</Link>}>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
                  {[["Fills replayed by verifier", formatInt(v.fills_checked)], ["Orders proposed", formatInt(v.intents)],
                    ["Approved by Compliance", formatInt(v.approvals)], ["Rejected", formatInt(v.rejections)],
                    ["Active breaches", formatInt(v.active_breaches)], ["Unsuitable trades", formatInt(v.unsuitable_trades)],
                    ["Final state matches ledger", v.final_state_matches === null ? "—" : v.final_state_matches ? "Yes" : "No"],
                    ["Audit chain", r.summary.audit_chain_valid ? "Valid" : "BROKEN"],
                    ["Passive-excursion client-days", `${formatInt(r.analysis.excursion_client_days)} (${formatPct(r.analysis.excursion_share)})`],
                    ["Audit records", formatInt(r.summary.audit_records)]].map(([k, val]) => (
                    <div key={k}><dt className="label">{k}</dt><dd className="num mt-0.5">{val}</dd></div>
                  ))}
                </dl>
                <p className="mt-4 text-xs text-muted">
                  "Active breach" = an executed trade that created or worsened a limit violation. "Passive excursion" = a limit crossed only by price moves, which no system can prevent; it is detected and cured, never worsened.
                </p>
              </Card>
            </div>
            <p className="text-xs text-faint">Synthetic data · run computed in {r.summary.runtime_s.toFixed(1)} s by the engine · every figure above is returned by the API.</p>
          </div>
        );
      }}
    </DataBoundary>
  );
}

export function Overview() {
  return <RunGate>{(run, variant) => <Body runId={run.id} variant={variant} />}</RunGate>;
}

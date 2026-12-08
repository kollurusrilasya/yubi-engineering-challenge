import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { BarsChart } from "../components/charts/charts";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, Pager, inputCls } from "../components/ui/DataTable";
import { formatInt } from "../lib/format";
import type { AuditRow, ComplianceData, Page, Variant } from "../lib/types";

const DEFENCES = [
  ["Strategy cannot trade", "The Strategy agent only proposes orders. It has a read-only ledger view and no reference to Execution."],
  ["Compliance gate", "Every order is checked against a projected post-trade copy of the account (rules below). A BUY outside the client's permitted instruments is rejected (R04)."],
  ["Signed approvals", "Approved orders carry an HMAC-SHA256 signature bound to the exact account version. Execution rejects forged, altered, replayed or stale approvals."],
  ["Sender-authorised bus", "Only Compliance may publish approvals and only Execution may publish fills; anything else is dropped and written to the audit log as SPOOF_BLOCKED."],
  ["Ledger invariants", "The ledger is the only writer of account state and refuses negative cash or negative holdings."],
  ["Independent verifier", "After the run, separate code replays the audit log, re-computes every limit and re-checks every executed trade. 'Zero breaches' is reported only if it agrees."],
];

function Audit({ runId, variant, kinds }: { runId: string; variant: Variant; kinds: string[] }) {
  const [kind, setKind] = useState(""); const [client, setClient] = useState(""); const [page, setPage] = useState(1);
  const st = useRunData<Page<AuditRow>>(runId, variant, "audit", { kind, client_id: client, page, page_size: 15 });
  return (
    <Card title="Audit trail" subtitle="SHA-256 hash-chained record of every decision. Each record's hash covers the previous one, so any edit breaks the chain. (Bulky market snapshots are counted but not listed.)">
      <div className="mb-4 flex flex-wrap gap-3">
        <select aria-label="Filter by record kind" className={inputCls} value={kind} onChange={(e) => { setKind(e.target.value); setPage(1); }}>
          <option value="">All record kinds</option>{kinds.map((k) => <option key={k}>{k}</option>)}</select>
        <input aria-label="Filter by client" className={inputCls} placeholder="Client ID, e.g. C007" value={client} onChange={(e) => { setClient(e.target.value.toUpperCase()); setPage(1); }} />
      </div>
      <div className="-mx-5 -mb-5">
        <DataBoundary state={st}>{(d) => (<>
          <DataTable rows={d.items} rowKey={(r) => String(r.seq)} empty="No audit records match." cols={[
            { key: "s", header: "#", render: (r) => r.seq, align: "right" },
            { key: "d", header: "Day", render: (r) => r.day, align: "right" },
            { key: "k", header: "Kind", render: (r) => <Badge tone={r.kind === "REJECTED" || r.kind === "SPOOF_BLOCKED" ? "warn" : r.kind === "FILL" ? "ok" : "neutral"}>{r.kind}</Badge> },
            { key: "a", header: "Agent", render: (r) => r.agent },
            { key: "p", header: "Detail", className: "max-w-[28rem] truncate text-xs text-muted", render: (r) => <span title={JSON.stringify(r.payload)}>{JSON.stringify(r.payload)}</span> },
            { key: "h", header: "Hash", render: (r) => <code className="text-[11px] text-faint" title={r.hash}>{r.hash.slice(0, 12)}…</code> },
          ]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
        </>)}</DataBoundary>
      </div>
    </Card>
  );
}

function Body({ runId, variant }: { runId: string; variant: Variant }) {
  const st = useRunData<ComplianceData>(runId, variant, "compliance");
  return (
    <DataBoundary state={st}>
      {(c) => {
        const v = c.verification;
        const clean = v.ok && v.active_breaches === 0 && v.unsuitable_trades === 0 && c.audit_chain_valid;
        const Icon = clean ? CheckCircle2 : ShieldAlert;
        return (
          <div className="space-y-6">
            <div className={`card flex flex-wrap items-center gap-4 p-5 ${clean ? "border-ok/40" : "border-bad/50"}`}>
              <Icon className={`h-9 w-9 ${clean ? "text-ok" : "text-bad"}`} aria-hidden />
              <div className="min-w-0 flex-1">
                <h2 className="text-lg font-semibold">{clean ? "Independent verification passed" : "Verification found problems"}</h2>
                <p className="text-sm text-muted">{formatInt(v.fills_checked)} executed trades replayed from the audit log: {v.active_breaches} active breaches, {v.unsuitable_trades} unsuitable trades, audit chain {c.audit_chain_valid ? "valid" : "BROKEN"}, final state {v.final_state_matches ? "matches" : "does not match"} the live ledger.</p>
                <p className="mt-1 text-xs text-faint">{c.verifier_note}</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6 text-sm">
              {[["Orders proposed", v.intents], ["Approved", v.approvals], ["Rejected", v.rejections], ["Fills verified", v.fills_checked], ["Spoofed msgs blocked", v.spoof_attempts_blocked], ["Audit records", c.audit_records]].map(([k, n]) => (
                <div key={String(k)} className="card p-4"><div className="label">{k}</div><div className="num mt-1 text-xl font-semibold">{formatInt(n as number)}</div></div>))}
            </div>
            <Card title="How unsuitable trades and breaches are prevented" subtitle="Defence in depth: six independent layers">
              <ol className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{DEFENCES.map(([t, d], i) => (
                <li key={t} className="flex gap-3"><span className="num flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand/15 text-xs text-brand">{i + 1}</span>
                  <div><div className="text-sm font-medium">{t}</div><p className="mt-0.5 text-xs text-muted">{d}</p></div></li>))}</ol>
            </Card>
            <div className="grid gap-6 xl:grid-cols-3">
              <Card className="xl:col-span-2" title="Compliance rules enforced pre-trade" subtitle="Hard rules reject outright. Limit rules use a monotone-cure test: a trade may never create a limit violation or worsen an existing one, but may reduce it.">
                <div className="-m-5"><DataTable rows={c.rules} rowKey={(r) => r.code} cols={[
                  { key: "c", header: "Code", render: (r) => <code className="text-xs">{r.code}</code> },
                  { key: "k", header: "Type", render: (r) => <Badge tone={r.kind === "hard" ? "brand" : "neutral"}>{r.kind}</Badge> },
                  { key: "d", header: "Rule", className: "!whitespace-normal text-muted", render: (r) => r.description },
                  { key: "n", header: "Rejections", render: (r) => formatInt(c.rejection_codes[r.code] ?? 0), align: "right" },
                ]} /></div>
              </Card>
              <Card title="Rejections by rule" subtitle="Orders Compliance blocked in this run">
                {Object.keys(c.rejection_codes).length ? <BarsChart horizontal color="#f5b942" height={260} data={Object.entries(c.rejection_codes).map(([name, value]) => ({ name, value }))} /> : <p className="text-sm text-muted">No orders were rejected.</p>}
              </Card>
            </div>
            <Card title="Policy violations & portfolio-constraint breaches" subtitle="Findings returned by the independent verifier">
              {c.findings.length ? <pre className="max-h-72 overflow-auto text-xs text-bad">{JSON.stringify(c.findings, null, 2)}</pre>
                : <p className="text-sm text-muted">The verifier returned <b className="text-fg">no findings</b>: no executed trade created or worsened a limit violation, and none was unsuitable for its client. Limits crossed purely by price drift are tracked separately as passive excursions on the Risk page.</p>}
            </Card>
            <Audit runId={runId} variant={variant} kinds={Object.keys(c.audit_kind_counts).filter((k) => k !== "MARKET")} />
          </div>
        );
      }}
    </DataBoundary>
  );
}
export function Compliance() { return <RunGate>{(run, v) => <Body runId={run.id} variant={v} />}</RunGate>; }

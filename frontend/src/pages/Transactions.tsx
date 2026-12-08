import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, Pager, inputCls } from "../components/ui/DataTable";
import { formatInr, formatNum } from "../lib/format";
import type { Fill, Meta, Page, Rejected, Variant } from "../lib/types";
import { useApi } from "../hooks/useApi";
import { api } from "../lib/api";

function Body({ runId, variant }: { runId: string; variant: Variant }) {
  const meta = useApi<Meta>((s) => api.meta(s), []);
  const [kind, setKind] = useState<"fills" | "rejections">("fills");
  const [client, setClient] = useState(""); const [inst, setInst] = useState(""); const [side, setSide] = useState("");
  const [from, setFrom] = useState(""); const [to, setTo] = useState(""); const [code, setCode] = useState(""); const [page, setPage] = useState(1);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  const params = { kind, client_id: client, instrument_id: inst, side, day_from: from, day_to: to, code: kind === "rejections" ? code : "", page, page_size: 20 };
  const link = (id: string) => <Link className="hover:underline" to={`/clients/${id}`}>{id}</Link>;
  const sideB = (s: string) => <Badge tone={s === "BUY" ? "ok" : "warn"}>{s}</Badge>;
  return (
    <Card title="Order history" subtitle="Executed fills carry the Compliance approval id that authorised them; rejected orders show the rule that blocked them.">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div role="tablist" className="flex rounded-lg border border-line p-0.5">
          {(["fills", "rejections"] as const).map((k) => (
            <button key={k} role="tab" aria-selected={kind === k} onClick={() => { setKind(k); setPage(1); }}
              className={`rounded-md px-3 py-1.5 text-sm ${kind === k ? "bg-brand/15 text-brand" : "text-muted hover:text-fg"}`}>{k === "fills" ? "Executed" : "Rejected"}</button>))}
        </div>
        <input aria-label="Client ID" className={`${inputCls} w-32`} placeholder="Client ID" value={client} onChange={(e) => reset(setClient)(e.target.value.toUpperCase())} />
        <select aria-label="Instrument" className={inputCls} value={inst} onChange={(e) => reset(setInst)(e.target.value)}>
          <option value="">All instruments</option>{meta.data?.universe.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
        <select aria-label="Side" className={inputCls} value={side} onChange={(e) => reset(setSide)(e.target.value)}>
          <option value="">Buy & sell</option><option>BUY</option><option>SELL</option></select>
        <input aria-label="From day" type="number" min={0} className={`${inputCls} w-24`} placeholder="From day" value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
        <input aria-label="To day" type="number" min={0} className={`${inputCls} w-24`} placeholder="To day" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
        {kind === "rejections" && <select aria-label="Rejection code" className={inputCls} value={code} onChange={(e) => reset(setCode)(e.target.value)}>
          <option value="">Any rule</option>{meta.data?.rules.map((r) => <option key={r.code}>{r.code}</option>)}</select>}
      </div>
      <div className="-mx-5 -mb-5">
        <Rows key={kind} runId={runId} variant={variant} kind={kind} params={params} onPage={setPage} link={link} sideB={sideB} />
      </div>
    </Card>
  );
}

type Params = Record<string, string | number | undefined>;
function Rows({ runId, variant, kind, params, onPage: setPage, link, sideB }: { runId: string; variant: Variant; kind: "fills" | "rejections"; params: Params;
  onPage: (p: number) => void; link: (id: string) => ReactNode; sideB: (s: string) => ReactNode }) {
  const st = useRunData<Page<Fill | Rejected>>(runId, variant, "transactions", params);
  return (
        <DataBoundary state={st}>{(d) => (<>
          {kind === "fills" ? (
            <DataTable<Fill> rows={d.items as Fill[]} rowKey={(r) => String(r.seq)} empty="No executed trades match these filters." cols={[
              { key: "d", header: "Day", render: (r) => r.day, align: "right" },
              { key: "c", header: "Client", render: (r) => link(r.client_id) },
              { key: "s", header: "Type", render: (r) => sideB(r.side) },
              { key: "i", header: "Instrument", render: (r) => r.instrument_name },
              { key: "q", header: "Quantity", render: (r) => formatNum(r.quantity, 2), align: "right" },
              { key: "p", header: "Price", render: (r) => formatNum(r.price), align: "right" },
              { key: "n", header: "Amount", render: (r) => formatInr(r.notional_inr, false), align: "right" },
              { key: "f", header: "Cost", render: (r) => formatInr(r.cost_inr, false), align: "right" },
              { key: "t", header: "Trigger", render: (r) => <span className="text-xs text-muted">{r.trigger ?? "—"}</span> },
              { key: "a", header: "Compliance approval", render: (r) => <code className="text-[11px] text-faint" title={`${r.approval_id} — ${r.compliance}`}>{r.approval_id.slice(0, 10)}…</code> },
              { key: "st", header: "Status", render: (r) => <Badge tone="ok" dot>{r.status}</Badge> },
            ]} />
          ) : (
            <DataTable<Rejected> rows={d.items as Rejected[]} rowKey={(r) => String(r.seq)} empty="No rejected orders match these filters." cols={[
              { key: "d", header: "Day", render: (r) => r.day, align: "right" },
              { key: "c", header: "Client", render: (r) => link(r.client_id) },
              { key: "s", header: "Type", render: (r) => sideB(r.side) },
              { key: "i", header: "Instrument", render: (r) => r.instrument_id },
              { key: "q", header: "Quantity", render: (r) => formatNum(r.quantity, 2), align: "right" },
              { key: "r", header: "Rule", render: (r) => r.codes.map((c) => <code key={c} className="mr-1 text-xs">{c}</code>) },
              { key: "g", header: "Stage", render: (r) => r.stage },
              { key: "m", header: "Reason", className: "text-xs text-muted", render: (r) => r.detail },
              { key: "st", header: "Status", render: (r) => <Badge tone="warn" dot>{r.status}</Badge> },
            ]} />
          )}
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
        </>)}</DataBoundary>
  );
}
export function Transactions() { return <RunGate>{(run, v) => <Body runId={run.id} variant={v} />}</RunGate>; }

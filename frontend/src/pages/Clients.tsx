import { Search } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { DataBoundary, RunGate, useRunData } from "../components/run/RunGate";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, Pager, inputCls } from "../components/ui/DataTable";
import { formatInr, formatNum, formatPct } from "../lib/format";
import type { ClientRow, Page, Variant } from "../lib/types";

const BAND = ["", "Conservative", "Moderately cons.", "Balanced", "Growth", "Aggressive"];

function List({ runId, variant }: { runId: string; variant: Variant }) {
  const nav = useNavigate();
  const [q, setQ] = useState(""); const [band, setBand] = useState(""); const [sort, setSort] = useState("client_id");
  const [desc, setDesc] = useState(false); const [page, setPage] = useState(1);
  const state = useRunData<Page<ClientRow>>(runId, variant, "clients", { q, band, sort, desc, page, page_size: 15 });
  const onSort = (k: string) => { if (k === sort) setDesc(!desc); else { setSort(k); setDesc(k !== "client_id"); } setPage(1); };
  return (
    <Card title="Client directory" subtitle="Every account in the run, with realised results">
      <div className="mb-4 flex flex-wrap gap-3">
        <label className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-faint" aria-hidden />
          <input aria-label="Search clients" className={`${inputCls} pl-9`} placeholder="Search ID or name" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </label>
        <select aria-label="Filter by risk band" className={inputCls} value={band} onChange={(e) => { setBand(e.target.value); setPage(1); }}>
          <option value="">All risk profiles</option>
          {[1, 2, 3, 4, 5].map((b) => <option key={b} value={b}>Band {b} · {BAND[b]}</option>)}
        </select>
      </div>
      <div className="-mx-5 -mb-5">
        <DataBoundary state={state}>
          {(d) => (<>
            <DataTable rows={d.items} rowKey={(r) => r.client_id} sort={sort} desc={desc} onSort={onSort}
              onRowClick={(r) => nav(`/clients/${r.client_id}`)}
              cols={[
                { key: "id", header: "Client", sortKey: "client_id", render: (r) => <div><div className="font-medium">{r.client_id}</div><div className="text-xs text-muted">{r.display_name}</div></div> },
                { key: "b", header: "Risk band", sortKey: "risk_band", render: (r) => <Badge tone={r.frozen ? "bad" : "brand"}>{r.frozen ? "Frozen" : `Band ${r.risk_band}`}{r.effective_band && r.effective_band !== r.risk_band ? ` → ${r.effective_band}` : ""}</Badge> },
                { key: "h", header: "Horizon", render: (r) => `${r.horizon_years.toFixed(1)} y`, align: "right" },
                { key: "i", header: "Initial", render: (r) => formatInr(r.initial_capital_inr), align: "right" },
                { key: "n", header: "Final NAV", sortKey: "final_nav_inr", render: (r) => formatInr(r.final_nav_inr), align: "right" },
                { key: "r", header: "Ann. return", render: (r) => formatPct(r.ann_return), align: "right" },
                { key: "s", header: "Sharpe", sortKey: "sharpe", render: (r) => formatNum(r.sharpe), align: "right" },
                { key: "d", header: "Max DD", sortKey: "max_drawdown", render: (r) => formatPct(r.max_drawdown), align: "right" },
                { key: "f", header: "Trades", render: (r) => r.fills, align: "right" },
              ]} empty="No clients match these filters." />
            <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>)}
        </DataBoundary>
      </div>
    </Card>
  );
}
export function Clients() { return <RunGate>{(run, v) => <List runId={run.id} variant={v} />}</RunGate>; }

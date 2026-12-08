import { ArrowRight, Bot, Database, FileCheck2, Gavel, LineChart, Scale, ShieldCheck, Zap, type LucideIcon } from "lucide-react";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable } from "../components/ui/DataTable";
import { Spinner } from "../components/ui/States";
import { useApi } from "../hooks/useApi";
import { api } from "../lib/api";
import { formatPct } from "../lib/format";

const AGENTS: { icon: LucideIcon; name: string; file: string; role: string; trades: string }[] = [
  { icon: Database, name: "Market Data", file: "agents/market_data.py", role: "Validates each day's prices (non-finite, ≤ 0, > 50% jumps, stale > 3 days), keeps the EWMA covariance (λ = 0.94) and publishes the market snapshot.", trades: "No" },
  { icon: Scale, name: "Suitability", file: "agents/suitability.py", role: "Turns each client profile into an Investment Policy (permitted instruments, caps, volatility budget, drawdown limit). Freezes infeasible profiles instead of crashing.", trades: "No" },
  { icon: LineChart, name: "Risk", file: "agents/risk.py", role: "Flow-adjusted drawdown, NORMAL ↔ DE_RISK mode with hysteresis and a 63-day cool-down, and detection of passive limit excursions.", trades: "No" },
  { icon: Bot, name: "Strategy", file: "agents/strategy.py", role: "Chooses rebalance triggers and target weights and proposes orders. Read-only ledger view; it can only propose.", trades: "No" },
  { icon: Gavel, name: "Compliance", file: "agents/compliance.py", role: "Pre-trade gate: evaluates each order against a projected post-trade account, then signs an approval or rejects with reason codes.", trades: "Authorises only" },
  { icon: Zap, name: "Execution", file: "agents/execution.py", role: "Re-verifies signature, replay, price, tradeability, account version and exact cost, then applies the fill to the ledger.", trades: "Yes — only with a valid signed approval" },
];

const FLOW = ["Market Data", "Risk", "Strategy", "Compliance", "Execution", "Ledger"];

export function Architecture() {
  const meta = useApi((s) => api.meta(s), []);
  return (
    <div className="space-y-6">
      <Card title="Multi-agent architecture" subtitle="Six agents communicate only through typed, immutable messages on a deterministic FIFO bus. There is no LLM in the trading path, so every run is reproducible and auditable.">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {FLOW.map((f, i) => (<span key={f} className="flex items-center gap-2"><span className="rounded-lg border border-line bg-raised px-3 py-1.5 font-medium">{f}</span>{i < FLOW.length - 1 && <ArrowRight className="h-4 w-4 text-faint" aria-hidden />}</span>))}
        </div>
        <p className="mt-4 text-xs text-muted">Daily cycle for each account: <code>DayStart</code> → <code>MarketSnapshot</code> → <code>RiskState</code> → <code>OrderBatch</code> (proposals) → <code>ApprovedOrder</code> or <code>Rejection</code> → <code>Fill</code>. Every message is written to a SHA-256 hash-chained audit log, which an independent replay verifier re-checks after the run.</p>
      </Card>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {AGENTS.map(({ icon: Icon, name, file, role, trades }) => (
          <div key={name} className="card p-5">
            <div className="flex items-center gap-3"><span className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand/10 text-brand"><Icon className="h-4 w-4" aria-hidden /></span>
              <div><div className="text-sm font-semibold">{name}</div><code className="text-[11px] text-faint">{file}</code></div></div>
            <p className="mt-3 text-xs leading-relaxed text-muted">{role}</p>
            <div className="mt-3"><Badge tone={trades === "No" ? "neutral" : trades === "Authorises only" ? "warn" : "ok"}>Can trade: {trades}</Badge></div>
          </div>))}
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Supporting components (not agents)">
          <ul className="space-y-3 text-sm">
            {[["Orchestrator", "Daily clock and client cash flows; no investment decisions."], ["Ledger", "Sole owner and writer of account state; refuses negative cash or holdings. Cash in integer paise, quantities in integer micro-units."],
              ["Audit log", "SHA-256 hash chain; editing any record breaks every later hash."], ["Replay verifier", "Rebuilds every account from the audit log with its own arithmetic and limit logic (shares no code with the gate) and reports any active breach or unsuitable trade."]].map(([k, v]) => (
              <li key={k} className="flex gap-3"><FileCheck2 className="mt-0.5 h-4 w-4 shrink-0 text-teal" aria-hidden /><span><b>{k}.</b> <span className="text-muted">{v}</span></span></li>))}
          </ul>
        </Card>
        <Card title="Portfolio workflow">
          <ol className="space-y-3 text-sm text-muted">
            <li><b className="text-fg">1 · Suitability.</b> Client band, horizon and restrictions become a policy. Horizons under 3 years are capped at band 2.</li>
            <li><b className="text-fg">2 · Allocation.</b> Strategic asset-class mix → exact projection onto class bounds → inverse-volatility split → illiquid cap → volatility targeting (85% of budget; half in DE_RISK).</li>
            <li><b className="text-fg">3 · Rebalancing.</b> Triggers: initial, risk-mode change, excursion, withdrawal, calendar (21 days), drift (5 pp). Small trades are skipped; orders are capped at 95% of 10% of average daily volume.</li>
            <li><b className="text-fg">4 · Risk.</b> EWMA volatility and flow-adjusted drawdown; breaching the band's drawdown limit enters DE_RISK, where only sells and cash buys are allowed.</li>
            <li><b className="text-fg">5 · Compliance & execution.</b> Gate, signed approval, execution re-check, ledger update, audit record.</li>
          </ol>
        </Card>
      </div>
      <Card title="Risk bands" subtitle="Live from the engine configuration (config/risk_bands.toml)">
        {meta.loading ? <Spinner /> : meta.data ? (
          <div className="-m-5"><DataTable rows={Object.entries(meta.data.bands)} rowKey={([k]) => k} cols={[
            { key: "b", header: "Band", render: ([k]) => k }, { key: "v", header: "Volatility budget", render: ([, b]) => formatPct(b.vol_budget, 0), align: "right" },
            { key: "d", header: "Drawdown limit", render: ([, b]) => formatPct(b.drawdown_limit, 0), align: "right" }, { key: "c", header: "Min cash", render: ([, b]) => formatPct(b.min_cash_weight, 0), align: "right" },
            { key: "i", header: "Max illiquid", render: ([, b]) => formatPct(b.max_illiquid_weight, 0), align: "right" }, { key: "r", header: "Max instrument risk", render: ([, b]) => b.max_instrument_risk, align: "right" },
          ]} /></div>) : <p className="text-sm text-muted">Configuration unavailable (API offline).</p>}
      </Card>
      <Card title="Instrument universe" subtitle="12 synthetic instruments — live from config/universe.toml">
        {meta.data && <div className="-m-5"><DataTable rows={meta.data.universe} rowKey={(u) => u.id} cols={[
          { key: "n", header: "Instrument", render: (u) => <div><div className="font-medium">{u.name}</div><code className="text-[11px] text-faint">{u.id}</code></div> },
          { key: "a", header: "Class", render: (u) => u.asset_class }, { key: "r", header: "Risk rating", render: (u) => u.risk_rating, align: "right" },
          { key: "m", header: "Max weight", render: (u) => formatPct(u.max_weight, 0), align: "right" },
          { key: "f", header: "Flags", render: (u) => <span className="flex gap-1">{u.illiquid && <Badge tone="warn">illiquid</Badge>}{u.international && <Badge>international</Badge>}{u.tags.map((t) => <Badge key={t}>{t}</Badge>)}</span> },
        ]} /></div>}
      </Card>
      <Card title="Assumptions and limitations" action={<ShieldCheck className="h-4 w-4 text-faint" aria-hidden />}>
        <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted">
          <li>All data is synthetic: a regime-switching generator, not calibrated to any real market or regulator.</li>
          <li>Execution is market-on-close at the day's price plus a modelled cost; there is no order book.</li>
          <li>The approval-signing key lives in the same process: it protects against bugs and forged messages, not malicious in-process code.</li>
          <li>The verifier and the gate read the same configuration, so a wrong limit value in the config would pass both.</li>
          <li>The drawdown limit triggers de-risking; it is not a hard loss cap. Zero breaches is evidence on the tested seeds and scenarios, not a proof for all inputs.</li>
        </ul>
      </Card>
    </div>
  );
}

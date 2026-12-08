import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CLASS_COLOR, CLASS_LABEL } from "../../lib/classes";
import { formatInr, formatPct } from "../../lib/format";
import type { SeriesPoint } from "../../lib/types";

const AX = { stroke: "#62759a", fontSize: 11, tickLine: false, axisLine: { stroke: "#22304a" } } as const;
const GRID = <CartesianGrid stroke="#22304a" strokeDasharray="3 3" vertical={false} />;
const TIP = { contentStyle: { background: "#111a2c", border: "1px solid #22304a", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#8fa3bf" }, itemStyle: { color: "#e6edf7" } };

function stressRanges(s: SeriesPoint[]): [number, number][] {
  const out: [number, number][] = []; let start: number | null = null;
  for (const p of s) {
    if (p.stress && start === null) start = p.day;
    if (!p.stress && start !== null) { out.push([start, p.day]); start = null; }
  }
  if (start !== null) out.push([start, s[s.length - 1].day]);
  return out;
}

export function AumChart({ series, height = 280 }: { series: SeriesPoint[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={series} margin={{ left: 4, right: 12, top: 8 }}>
        <defs><linearGradient id="aum" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#4f8cff" stopOpacity={0.35} /><stop offset="100%" stopColor="#4f8cff" stopOpacity={0} /></linearGradient></defs>
        {GRID}
        {stressRanges(series).map(([a, b]) => <ReferenceArea key={a} x1={a} x2={b} fill="#f5b942" fillOpacity={0.07} />)}
        <XAxis dataKey="day" {...AX} tickMargin={6} />
        <YAxis {...AX} width={88} tickFormatter={(v) => formatInr(v)} domain={["auto", "auto"]} />
        <Tooltip {...TIP} labelFormatter={(d) => `Day ${d}`} formatter={(v) => [formatInr(Number(v)), "AUM"]} />
        <Area dataKey="aum_inr" stroke="#4f8cff" strokeWidth={2} fill="url(#aum)" isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function CountsChart({ series }: { series: SeriesPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={series} margin={{ left: 4, right: 12, top: 8 }}>
        {GRID}
        <XAxis dataKey="day" {...AX} />
        <YAxis {...AX} width={32} allowDecimals={false} />
        <Tooltip {...TIP} labelFormatter={(d) => `Day ${d}`} />
        <Legend wrapperStyle={{ fontSize: 12, color: "#8fa3bf" }} />
        <Line dataKey="clients_in_excursion" name="Clients in passive excursion" stroke="#f5b942" dot={false} strokeWidth={2} isAnimationActive={false} />
        <Line dataKey="clients_in_de_risk" name="Clients in DE_RISK" stroke="#f87171" dot={false} strokeWidth={2} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function ClassDonut({ data, height = 220, money = false }: { data: Record<string, number>; height?: number; money?: boolean }) {
  const rows = Object.entries(data).filter(([, v]) => v > 0).map(([k, v]) => ({ key: k, name: CLASS_LABEL[k] ?? k, value: v }));
  const total = rows.reduce((a, r) => a + r.value, 0);
  return (
    <div className="flex flex-wrap items-center justify-center gap-4">
      <div style={{ width: height, height }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={rows} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={1} stroke="#111a2c" isAnimationActive={false}>
              {rows.map((r) => <Cell key={r.key} fill={CLASS_COLOR[r.key] ?? "#94a3b8"} />)}
            </Pie>
            <Tooltip {...TIP} formatter={(v) => (money ? formatInr(Number(v)) : formatPct(Number(v), 1))} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="space-y-1.5 text-xs">
        {rows.map((r) => (
          <li key={r.key} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: CLASS_COLOR[r.key] ?? "#94a3b8" }} />
            <span className="text-muted">{r.name}</span>
            <span className="num ml-auto pl-4 text-fg">{formatPct(r.value / total, 1)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BarsChart({ data, color = "#4f8cff", height = 220, horizontal = false }: { data: { name: string; value: number }[]; color?: string; height?: number; horizontal?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={horizontal ? "vertical" : "horizontal"} margin={{ left: horizontal ? 24 : 4, right: 12, top: 8 }}>
        {GRID}
        {horizontal ? (<><XAxis type="number" {...AX} allowDecimals={false} /><YAxis type="category" dataKey="name" {...AX} width={110} /></>)
          : (<><XAxis dataKey="name" {...AX} /><YAxis {...AX} width={32} allowDecimals={false} /></>)}
        <Tooltip {...TIP} cursor={{ fill: "rgb(255 255 255 / 0.04)" }} />
        <Bar dataKey="value" fill={color} radius={3} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function PathChart({ data, kind, limit, height = 220 }: { data: { day: number; v: number }[]; kind: "inr" | "pct"; limit?: number | null; height?: number }) {
  const fmt = (v: number) => (kind === "inr" ? formatInr(v) : formatPct(v, 1));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: 4, right: 12, top: 8 }}>
        {GRID}
        <XAxis dataKey="day" {...AX} />
        <YAxis {...AX} width={84} tickFormatter={fmt} domain={kind === "pct" ? [0, (m: number) => Math.max(m, (limit ?? 0) * 1.1)] : ["auto", "auto"]} />
        <Tooltip {...TIP} labelFormatter={(d) => `Day ${d}`} formatter={(v) => [fmt(Number(v)), kind === "inr" ? "NAV" : "Value"]} />
        {limit ? <ReferenceLine y={limit} stroke="#f87171" strokeDasharray="4 4" label={{ value: "limit", fill: "#f87171", fontSize: 11, position: "insideTopRight" }} /> : null}
        <Line dataKey="v" stroke="#2dd4bf" dot={false} strokeWidth={2} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

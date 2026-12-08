const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

/** ₹ amount in Indian grouping with Cr / L shorthand for large values. */
export function formatInr(v: number | null | undefined, compact = true): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const a = Math.abs(v);
  const sign = v < 0 ? "−" : "";
  if (compact && a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(2)} Cr`;
  if (compact && a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(2)} L`;
  return `${sign}₹${inr.format(a)}`;
}

export function formatPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${(v * 100).toFixed(digits)}%`;
}

export function formatNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatInt(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : inr.format(v);
}

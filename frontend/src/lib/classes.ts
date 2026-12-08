export const CLASS_LABEL: Record<string, string> = {
  CASH: "Cash", FIXED_INCOME: "Fixed income", EQUITY: "Equity", COMMODITY: "Commodity", REAL_ESTATE: "Real estate",
};
export const CLASS_COLOR: Record<string, string> = {
  CASH: "#64748b", FIXED_INCOME: "#2dd4bf", EQUITY: "#4f8cff", COMMODITY: "#f5b942", REAL_ESTATE: "#a78bfa",
};
/** The API reports cash both as the liquid-fund instrument and as settlement cash; merge them. */
export function mergeClasses(m: Record<string, number>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(m)) {
    const key = k.toUpperCase();
    out[key] = (out[key] ?? 0) + v;
  }
  return out;
}

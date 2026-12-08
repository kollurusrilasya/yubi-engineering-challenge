import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Variant } from "../../lib/types";

interface Ctx { runId: string; variant: Variant | null; select: (runId: string, variant?: Variant | null) => void }
const RunCtx = createContext<Ctx>({ runId: "default", variant: null, select: () => {} });
const KEY = "apms.run";

function load(): { runId: string; variant: Variant | null } {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (v && typeof v.runId === "string") return { runId: v.runId, variant: v.variant ?? null };
  } catch { /* storage unavailable */ }
  return { runId: "default", variant: null };
}

export function RunProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState(load);
  const value = useMemo<Ctx>(() => ({
    ...s,
    select: (runId, variant = null) => {
      setS({ runId, variant });
      try { localStorage.setItem(KEY, JSON.stringify({ runId, variant })); } catch { /* ignore */ }
    },
  }), [s]);
  return <RunCtx.Provider value={value}>{children}</RunCtx.Provider>;
}
export const useRunSelection = () => useContext(RunCtx);

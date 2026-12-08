import { Menu } from "lucide-react";
import { useLocation } from "react-router-dom";
import { api } from "../../lib/api";
import { useApi } from "../../hooks/useApi";
import { Badge } from "../ui/Badge";
import { NAV } from "./nav";

export function ApiStatus() {
  const { data, error, loading } = useApi((s) => api.health(s), [], 15000);
  if (loading) return <Badge>Connecting…</Badge>;
  if (error || !data) return <Badge tone="bad" dot>API offline</Badge>;
  const run = data.default_run;
  return (
    <div className="flex items-center gap-2">
      <Badge tone="ok" dot>API online</Badge>
      <span className="hidden text-xs text-muted sm:inline">
        Sample run: <span className="text-fg">{run}</span>
      </span>
    </div>
  );
}

export function Header({ onMenu }: { onMenu: () => void }) {
  const { pathname } = useLocation();
  const item = NAV.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
  return (
    <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-bg/85 px-4 backdrop-blur sm:px-8">
      <button className="rounded-md p-1.5 text-muted hover:text-fg lg:hidden" onClick={onMenu} aria-label="Open menu">
        <Menu className="h-5 w-5" />
      </button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-base font-semibold tracking-tight">{item?.title ?? "APMS"}</h1>
      </div>
      <span className="hidden sm:inline-flex"><Badge tone="warn">Synthetic data</Badge></span>
      <ApiStatus />
    </header>
  );
}

import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export function StatCard({ label, value, hint, icon: Icon, tone = "default" }: {
  label: string; value: ReactNode; hint?: ReactNode; icon?: LucideIcon; tone?: "default" | "ok" | "warn" | "bad";
}) {
  const color = { default: "text-fg", ok: "text-ok", warn: "text-warn", bad: "text-bad" }[tone];
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        {Icon && <Icon className="h-4 w-4 text-faint" aria-hidden />}
      </div>
      <div className={`num mt-2 text-2xl font-semibold tracking-tight ${color}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
    </div>
  );
}

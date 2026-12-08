import type { ReactNode } from "react";

const tones = {
  neutral: "border-line bg-raised text-muted",
  brand: "border-brand/30 bg-brand/10 text-brand",
  ok: "border-ok/30 bg-ok/10 text-ok",
  warn: "border-warn/30 bg-warn/10 text-warn",
  bad: "border-bad/30 bg-bad/10 text-bad",
};

export function Badge({ tone = "neutral", children, dot = false }: {
  tone?: keyof typeof tones; children: ReactNode; dot?: boolean;
}) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${tones[tone]}`}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />}
      {children}
    </span>
  );
}

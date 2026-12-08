import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { useApi } from "../../hooks/useApi";
import { api, type SimulationStatus } from "../../lib/api";
import { VARIANT_LABEL, type Variant } from "../../lib/types";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { ErrorState, Spinner } from "../ui/States";
import { useRunSelection } from "./RunContext";

/** Waits for the selected run to complete (polling the real status endpoint), then renders children. */
export function RunGate({ children }: { children: (run: SimulationStatus, variant: Variant) => ReactNode }) {
  const { runId, variant: want, select } = useRunSelection();
  const { data: run, error, loading, refetch } = useApi((s) => api.simulation(runId, s), [runId], 1500);

  if (loading) return <Spinner label="Contacting API…" />;
  if (error?.status === 404 && runId !== "default") {
    return (
      <Card><ErrorState error={new Error(`Run '${runId}' no longer exists on the server (runs are kept in memory).`)}
        onRetry={() => select("default")} /></Card>
    );
  }
  if (error && !run) return <Card><ErrorState error={error} onRetry={refetch} /></Card>;
  if (!run) return null;
  if (run.status === "failed") return <Card><ErrorState error={new Error(run.error ?? "simulation failed")} onRetry={() => select("default")} /></Card>;
  if (run.status !== "completed") {
    return (
      <Card>
        <div role="status" className="flex flex-col items-center gap-3 py-14 text-center">
          <Loader2 className="h-6 w-6 animate-spin text-brand" aria-hidden />
          <p className="text-sm font-medium">The engine is simulating {String(run.params.horizon_days)} days…</p>
          <p className="max-w-md text-xs text-muted">
            Status: <b>{run.status}</b>{run.elapsed_s !== null && <> · {run.elapsed_s.toFixed(0)} s elapsed</>}. This is a real run of the
            multi-agent engine (about 10 s per strategy); the page updates automatically when it finishes.
          </p>
        </div>
      </Card>
    );
  }
  const variant = (want && run.variants.includes(want) ? want : run.primary_variant) as Variant;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>Run</span><Badge tone="brand">{run.id === "default" ? "sample evaluation" : run.id}</Badge>
        <Badge>{String(run.params.client_source === "sample" ? "50 sample clients" : `${run.params.n_clients} generated clients`)}</Badge>
        <Badge>{String(run.params.horizon_days)} days</Badge>
        {run.params.scenario ? <Badge tone="warn">{String(run.params.scenario)}</Badge> : null}
        {run.variants.length > 1 ? (
          <select aria-label="Strategy variant" value={variant} className="rounded-md border border-line bg-raised px-2 py-1 text-xs text-fg"
            onChange={(e) => select(runId, e.target.value as Variant)}>
            {run.variants.map((v) => <option key={v} value={v}>{VARIANT_LABEL[v as Variant]}</option>)}
          </select>
        ) : <Badge>{VARIANT_LABEL[variant]}</Badge>}
      </div>
      {children(run, variant)}
    </div>
  );
}

export function useRunData<T>(runId: string, variant: Variant, part: string, params: Record<string, string | number | boolean | undefined | null> = {}) {
  return useApi<T>((s) => api.get<T>(api.sim(runId, part), { variant, ...params }, s), [runId, variant, part, JSON.stringify(params)]);
}

export function DataBoundary<T>({ state, children }: { state: ReturnType<typeof useApi<T>>; children: (d: T) => ReactNode }) {
  if (state.loading && !state.data) return <Spinner />;
  if (state.error && !state.data) return <ErrorState error={state.error} onRetry={state.refetch} />;
  if (!state.data) return null;
  return <>{children(state.data)}</>;
}

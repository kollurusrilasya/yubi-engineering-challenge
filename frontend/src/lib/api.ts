// Typed client for the APMS FastAPI service. Every number shown in the UI comes through here.

export const API_BASE: string = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export type RunStatus = "queued" | "running" | "completed" | "failed";

export interface Health {
  status: "ok";
  engine: string;
  default_run: RunStatus | "disabled";
}

export interface SimulationStatus {
  id: string;
  status: RunStatus;
  params: Record<string, unknown>;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  elapsed_s: number | null;
  error: string | null;
  variants: string[];
  primary_variant: string;
  progress: null;
}

export async function request<T>(path: string, init?: RequestInit & { signal?: AbortSignal }): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers },
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the APMS API. It may be starting up (free hosting sleeps when idle) or offline.");
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* non-JSON error body: keep the status text */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

type Params = Record<string, string | number | boolean | undefined | null>;
function qs(p?: Params): string {
  const u = new URLSearchParams();
  Object.entries(p ?? {}).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && u.set(k, String(v)));
  const s = u.toString();
  return s ? `?${s}` : "";
}
const get = <T>(path: string, p?: Params, signal?: AbortSignal) => request<T>(path + qs(p), { signal });
const sim = (id: string, part: string) => `/api/simulations/${encodeURIComponent(id)}/${part}`;

export const api = {
  get,
  meta: (signal?: AbortSignal) => get<import("./types").Meta>("/api/meta", undefined, signal),
  benchmarks: (signal?: AbortSignal) => get<Record<string, any>>("/api/benchmarks", undefined, signal),
  runs: (signal?: AbortSignal) => get<SimulationStatus[]>("/api/simulations", undefined, signal),
  startRun: (body: unknown) => request<SimulationStatus>("/api/simulations", { method: "POST", body: JSON.stringify(body) }),
  sim,
  health: (signal?: AbortSignal) => request<Health>("/api/health", { signal }),
  simulation: (id: string, signal?: AbortSignal) => request<SimulationStatus>(`/api/simulations/${id}`, { signal }),
};

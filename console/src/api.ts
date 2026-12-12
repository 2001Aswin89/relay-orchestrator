// Thin client for the Relay API. The token lives in sessionStorage only.

const TOKEN_KEY = "relay.token";

export const getToken = () => sessionStorage.getItem(TOKEN_KEY) ?? "";
export const setToken = (t: string) => sessionStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${getToken()}`,
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(res.status, err.code ?? "error", err.message ?? res.statusText);
  }
  return data as T;
}

export type RunStatus =
  | "queued"
  | "running"
  | "waiting_approval"
  | "succeeded"
  | "failed"
  | "cancelled";

export const RUN_STATUSES: RunStatus[] = [
  "queued",
  "running",
  "waiting_approval",
  "succeeded",
  "failed",
  "cancelled",
];

export interface WorkflowSummary {
  id: string;
  name: string;
  description: string | null;
  status: "draft" | "published";
  version: number;
  trigger_type: string | null;
  has_unpublished_changes: boolean;
  updated_at: string | null;
}

export interface RunError {
  code: string;
  message?: string;
  node_id?: string;
}

export interface RunSummary {
  id: string;
  workflow_id: string;
  workflow_version: number;
  status: RunStatus;
  trigger_type: string;
  current_node_id: string | null;
  steps_executed: number;
  ai_tokens_used: number;
  error: RunError | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface StepView {
  sequence: number;
  node_id: string;
  type: string;
  status: string;
  attempt: number;
  input: unknown;
  output: unknown;
  error: { code: string; message: string; retryable?: boolean } | null;
  tokens: { prompt: number; completion: number } | null;
  ai_attempts: unknown;
  idempotency_key: string | null;
  resume_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  approval_id: string | null;
}

export interface RunDetail extends RunSummary {
  input: unknown;
  cancel_requested: boolean;
  available_at: string;
  definition_snapshot: unknown;
  steps: StepView[];
}

export interface ApprovalView {
  id: string;
  run_id: string;
  workflow_id: string | null;
  node_id: string;
  message: string;
  status: string;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Health {
  status: string;
  worker_last_seen: string | null;
}

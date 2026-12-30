export type Status = "READY_FOR_REVIEW" | "ESCALATED" | "AUTO_HANDLED" | "RESOLVED" | "ANALYZING" | "FAILED";
export type Decision = "DRAFT_READY" | "NEEDS_CLARIFICATION" | "HUMAN_REVIEW";
export type Evidence = { id: string; source_type: string; title?: string; version?: string | null; turn?: number | null; summary: string; similarity?: number | null; limitation: string; cited?: boolean };
export type Stage = { name: string; outcome: string; duration_ms: number; status?: "pending" | "running" | "succeeded" | "failed" | "skipped" };
export type Workflow = {
  trace_id: string;
  decision: Decision;
  decision_summary: string;
  risk_level: "low" | "medium" | "high";
  reason_codes: string[];
  observed_facts: string[];
  missing_information: string[];
  claim_validation: string;
  confidence_calibration: string;
  model_version?: string;
  customer_goal?: string;
  evidence: Evidence[];
  stages: Stage[];
  turn?: number;
  previous_intent?: string | null;
  intent_changed?: boolean;
  corrections?: string[];
  conflicts?: string[];
  decision_factors?: { kind: "fact" | "policy" | "missing" | "rule"; text: string; source_id?: string | null }[];
  resolution_plan?: { action: string; owner: "customer" | "reviewer" | "system"; condition: string }[];
  validation_checks?: { name: string; passed: boolean; detail: string }[];
  degraded?: boolean;
  degraded_reason?: string | null;
  internal_notes?: string[];
  redacted_entities?: string[];
};
export type CaseSummary = {
  case_id: string;
  customer_message: string;
  status: Status;
  intent: string;
  intent_confidence: number;
  draft_response: string;
  escalation: { should_escalate: boolean; reason: string; reason_code: string };
  performance: { classification_ms: number; retrieval_ms: number; generation_ms: number; escalation_ms: number; total_ms: number };
  priority?: Priority;
  title?: string;
  risk_level?: "low" | "medium" | "high" | null;
  created_at?: string;
  updated_at?: string;
};
export type Priority = "high" | "medium" | "normal";
export type Activity = { case_id: string; title: string; event_type: string; actor: string; created_at: string; draft_revision: number | null };
export type Overview = { total_cases: number; status_counts: Record<string, number>; escalation_rate: number | null; average_response_ms: number | null };
export type Diagnostics = { ready: boolean; database: string; retrieval_corpus: string; model: string; model_name: string; model_latency_ms: number | null; mode?: "synthetic_demo" | "live" };
export type Identity = { id: string; workspace_id: string; role: string };
export type CopilotCommand = "summarize" | "draft_reply" | "explain_escalation" | "find_policy" | "next_step";
export type CopilotAnswer = {
  case_id: string; draft_revision: number; command: CopilotCommand | null; supported: boolean; answered_by: string; text: string;
  sources: { id: string; title: string; version: string | null; excerpt: string; cited: boolean }[];
  suggestion: { reply: string; same_as_current: boolean; failed_checks: string[] } | null;
};
export type SupportCase = CaseSummary & {
  draft_revision: number;
  classification_reason: string;
  generation_model: string;
  grounded: boolean;
  retrieved_cases: { customer_text: string; historical_response: string; similarity: number }[];
  workflow?: Workflow | null;
};
export type CaseEvent = { event_type: string; actor: string; created_at: string; metadata?: Record<string, unknown> | null };
export type Message = { id: string; sequence: number; actor?: string | null; kind: string; provenance: string; content: string; draft_revision: number | null; created_at: string; workflow?: Workflow | null };

export const API = "/api/backend/support";
export const STAGES = ["intake", "understand", "plan", "retrieve", "assess", "decide", "generate", "validate", "correct", "final_gate"];
export const STAGE_LABELS: Record<string, string> = {
  intake: "Read message", understand: "Understand issue", plan: "Plan resolution", retrieve: "Find evidence", assess: "Check what's missing",
  decide: "Choose route", generate: "Write reply", validate: "Check reply", correct: "Correct draft", final_gate: "Final gate",
};

export class ApiError extends Error {
  constructor(message: string, readonly code: string, readonly retryable: boolean, readonly reference: string | null, readonly retryAfter: number | null) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers }, cache: "no-store" });
  } catch {
    if (init?.signal?.aborted) throw new ApiError("Stopped.", "CANCELLED", true, null, null);
    throw new ApiError("Couldn't reach the support service. Check that it is running, then try again.", "NETWORK_ERROR", true, null, null);
  }
  const data = await response.json().catch(() => null);
  if (response.ok && data !== null) return data as T;
  const detail = data?.error ?? data ?? {};
  throw new ApiError(
    detail.message || `The support service returned an unreadable response (${response.status}).`,
    detail.code || "REQUEST_FAILED",
    detail.retryable ?? response.status >= 500,
    data?.request_id || response.headers.get("X-Request-ID"),
    Number(response.headers.get("Retry-After")) || null,
  );
}

/** Send a keyed request. If an earlier attempt is still running, wait for that result instead of starting another. */
export async function submit<T>(path: string, key: string, body: unknown): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    try {
      return await api<T>(path, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify(body) });
    } catch (cause) {
      if (!(cause instanceof ApiError) || cause.code !== "ANALYSIS_IN_PROGRESS" || attempt >= 30) throw cause;
      await new Promise((resolve) => setTimeout(resolve, (cause.retryAfter ?? 2) * 1000));
    }
  }
}

export function pretty(value: string) {
  const text = value.toLowerCase().replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
export function time(value: number) {
  return value < 1 ? "<1 ms" : value < 1000 ? `${Math.round(value)} ms` : `${(value / 1000).toFixed(1)} s`;
}
export function clock(value: string) {
  return new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
export function hour(value: string) {
  return new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
export const STATUS_LABELS: Record<Status, string> = {
  READY_FOR_REVIEW: "Pending review", ESCALATED: "With a specialist", AUTO_HANDLED: "Approved, not sent", RESOLVED: "Resolved", ANALYZING: "Analyzing", FAILED: "Failed",
};
export function statusTone(status: Status) {
  return status === "ESCALATED" ? "warning" : status === "RESOLVED" ? "success" : status === "AUTO_HANDLED" ? "teal" : status === "FAILED" ? "danger" : "indigo";
}
export const DECISIONS: Record<Decision, { label: string; tone: string }> = {
  DRAFT_READY: { label: "Draft ready", tone: "indigo" },
  NEEDS_CLARIFICATION: { label: "Clarification needed", tone: "violet" },
  HUMAN_REVIEW: { label: "Human review", tone: "warning" },
};
export const INTENTS = ["account_or_access", "order_status", "delivery_late", "delivery_promise", "delivered_not_received", "missing_or_wrong_item", "damaged_item_or_package", "return_or_refund", "payment_or_charge", "prime_membership", "product_or_device_help", "customer_service_followup", "other_or_unclear"];
export const EVENT_LABELS: Record<string, string> = {
  CASE_CREATED: "Case created", CASE_APPROVED: "Reply approved", CASE_ESCALATED: "Escalated to a specialist", CASE_RESOLVED: "Case resolved", CASE_FAILED: "Analysis failed",
  DRAFT_EDITED: "Draft edited", CUSTOMER_TURN_ADDED: "Customer replied", CASE_REOPENED: "Case reopened", SPECIALIST_REPLY_RECORDED: "Specialist reply saved", DRAFT_REJECTED: "Draft rejected",
};
export const caseTitle = (item: CaseSummary) => item.title || pretty(item.intent);
export function ago(value: string) {
  const seconds = Math.round((Date.now() - new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`).getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return seconds < 604800 ? `${Math.floor(seconds / 86400)}d ago` : clock(value);
}
export function writer(model?: string) {
  return !model || model === "DeterministicResponseGenerator" || model === "FallbackResponseGenerator" ? "Approved policy (no language model)" : model;
}

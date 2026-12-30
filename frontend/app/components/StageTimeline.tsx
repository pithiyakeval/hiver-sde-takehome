import { Check, ChevronDown, Circle, Clock3, LoaderCircle, Minus, TriangleAlert } from "lucide-react";
import { CaseEvent, clock, EVENT_LABELS, Stage, STAGE_LABELS, SupportCase, time, Workflow, writer } from "../lib/support";

const icons = { succeeded: Check, failed: TriangleAlert, skipped: Minus, running: LoaderCircle, pending: Circle, waiting: Clock3 };
const words = { succeeded: "Done", failed: "Needs attention", skipped: "Not needed", running: "Running", pending: "Not started", waiting: "Waiting" };
type State = keyof typeof icons;

function Row({ name, label, state, meta, share, children }: { name: string; label: string; state: State; meta?: string; share?: number; children?: React.ReactNode }) {
  const Icon = icons[state];
  const head = <><span className="stage-icon" aria-hidden><Icon size={13} /></span><strong>{label}</strong><span className="stage-state">{words[state]}</span>{meta && <span className="stage-time">{meta}</span>}{share !== undefined && <span className="stage-bar" aria-hidden><i style={{ width: `${Math.max(share * 100, 1)}%` }} /></span>}</>;
  return (
    <li className={`stage stage-${state}`} data-stage={name} data-status={state}>
      {children ? <details><summary>{head}<ChevronDown size={14} className="chevron" aria-hidden /></summary><div className="stage-body">{children}</div></details> : <div className="stage-row">{head}</div>}
    </li>
  );
}

/** Live progress: states come from the server while a request runs. */
export function LiveStages({ stages }: { stages: Stage[] }) {
  return <ol className="stages" data-testid="live-stages">{stages.map((stage) => <Row key={stage.name} name={stage.name} label={STAGE_LABELS[stage.name] ?? stage.name} state={stage.status ?? "succeeded"} meta={stage.status === "succeeded" ? time(stage.duration_ms) : undefined} />)}</ol>;
}

const HUMAN = ["CASE_APPROVED", "DRAFT_REJECTED", "CASE_ESCALATED", "SPECIALIST_REPLY_RECORDED", "CASE_RESOLVED"];

/** Saved record of one draft, followed by what people did with it. */
export function CaseTimeline({ selected, workflow, events, current }: { selected: SupportCase; workflow: Workflow; events: CaseEvent[]; current: boolean }) {
  const policies = workflow.evidence.filter((item) => item.source_type === "approved_policy");
  const failed = (workflow.validation_checks ?? []).filter((check) => !check.passed);
  // Only decisions made after the latest customer message belong to the current draft.
  const since = events.map((event) => event.event_type).lastIndexOf("CUSTOMER_TURN_ADDED");
  const human = events.slice(since + 1).filter((event) => HUMAN.includes(event.event_type) && event.actor !== "system");
  const last = human.at(-1);
  const review: State = selected.status === "READY_FOR_REVIEW" ? "waiting" : selected.status === "ESCALATED" && last?.event_type !== "SPECIALIST_REPLY_RECORDED" ? "waiting" : selected.status === "FAILED" ? "pending" : "succeeded";
  const total = workflow.stages.reduce((sum, stage) => sum + stage.duration_ms, 0) || 1;
  const detail: Record<string, React.ReactNode> = {
    retrieve: <p>{policies.length ? `Policy found: ${policies.map((item) => `${item.id} ${item.title ?? ""}`.trim()).join(", ")}.` : "No verified policy source available."}</p>,
    generate: <p>Written by: {writer(workflow.model_version)}.{workflow.degraded && " The language model's version could not be used."}</p>,
    validate: failed.length ? <ul>{failed.map((check) => <li key={check.name}>{check.detail}</li>)}</ul> : null,
    decide: <p>{workflow.decision_summary}</p>,
  };
  return (
    <ol className="stages">
      {workflow.stages.map((stage) => {
        const state = stage.status ?? "succeeded";
        return <Row key={stage.name} name={stage.name} label={STAGE_LABELS[stage.name] ?? stage.name} state={state} meta={state === "skipped" || state === "pending" ? undefined : time(stage.duration_ms)} share={state === "skipped" || state === "pending" ? undefined : stage.duration_ms / total}><p>{stage.outcome}</p>{detail[stage.name]}</Row>;
      })}
      {current && <>
        <Row name="human_review" label="Human review" state={review}>
          {human.length ? <ul>{human.map((event, index) => <li key={index}>{EVENT_LABELS[event.event_type]} by {event.actor}, {clock(event.created_at)}</li>)}</ul> : null}
          {review === "waiting" && <p>{selected.status === "ESCALATED" ? "A specialist needs to answer this customer." : `Draft ${selected.draft_revision} needs a decision.`}</p>}
          {review === "pending" && <p>The analysis did not finish.</p>}
        </Row>
        <Row name="case_outcome" label="Case outcome" state={selected.status === "RESOLVED" ? "succeeded" : selected.status === "FAILED" ? "failed" : "waiting"}>
          <p>{selected.status === "RESOLVED" ? "Resolved by a person." : selected.status === "AUTO_HANDLED" ? "The reply is approved but the case is still open." : selected.status === "FAILED" ? "The analysis failed." : "Still open."} Nothing was sent to a customer.</p>
        </Row>
      </>}
    </ol>
  );
}

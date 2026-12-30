"use client";

import { ReactNode, useEffect, useState } from "react";
import { ArrowRight, BookOpenCheck, ChevronDown, CircleCheck, CircleHelp, FileSearch, GitBranch, Info, ListChecks, MessageSquareQuote, Scale, ScrollText, ShieldCheck, TriangleAlert, Workflow as WorkflowIcon } from "lucide-react";
import { CaseEvent, clock, DECISIONS, Evidence, EVENT_LABELS, pretty, SupportCase, time, Workflow, writer } from "../lib/support";
import { RiskMeter } from "./CaseHeader";
import { CaseTimeline } from "./StageTimeline";
import { CopyButton, Empty, PriorityBadge } from "./ui";

export type CardId = "decision" | "evidence" | "plan" | "timeline" | "checks" | "audit";
export type Focus = { card: CardId; evidence?: string; at: number };
const NAV: [CardId, string][] = [["decision", "Decision"], ["evidence", "Evidence"], ["plan", "Plan"], ["timeline", "Timeline"], ["audit", "Audit"]];
const NO_POLICY = "No verified policy source available.";
const SOURCES = [
  { type: "approved_policy", title: "Approved policy", note: "Can support instructions in the reply.", none: NO_POLICY },
  { type: "customer_message", title: "Customer messages", note: "What the customer told us. Not verified.", none: "None recorded." },
  { type: "historical_example", title: "Past conversations", note: "Useful for wording only. They prove nothing about this customer.", none: "None similar enough." },
];

function Card({ id, title, icon, summary, open, onToggle, children }: { id: CardId; title: string; icon: ReactNode; summary?: ReactNode; open: boolean; onToggle: () => void; children: ReactNode }) {
  return (
    <section className={`ins-card ins-${id}`} id={`card-${id}`} aria-labelledby={`card-title-${id}`}>
      <h2><button aria-expanded={open} aria-controls={`card-body-${id}`} onClick={onToggle}><span className="ins-icon" aria-hidden>{icon}</span><span id={`card-title-${id}`} className="grow">{title}</span>{summary && <span className="ins-summary">{summary}</span>}<ChevronDown size={16} className="chevron" aria-hidden /></button></h2>
      {open && <div className="ins-body" id={`card-body-${id}`}>{children}</div>}
    </section>
  );
}

function EvidenceItem({ item, highlighted }: { item: Evidence; highlighted: boolean }) {
  const percent = item.similarity == null ? null : Math.round(item.similarity * 100);
  return (
    <details className={`evidence-item source-${item.source_type} ${highlighted ? "is-highlighted" : ""}`} id={`evidence-${item.id}`} open={highlighted || undefined}>
      <summary><span className="evidence-name">{item.source_type === "approved_policy" && <b>{item.id}</b>}{item.title || "Past conversation"}</span>{item.cited && <span className="badge tone-teal">Used in reply</span>}<span className="evidence-excerpt">{item.summary}</span>
        {percent != null && <span className="match"><span aria-hidden><i style={{ width: `${percent}%` }} /></span>{percent}% {item.source_type === "approved_policy" ? "word overlap" : "text similarity"}</span>}</summary>
      <dl className="facts">{item.version && <div><dt>Version</dt><dd>{item.version}</dd></div>}<div><dt>Limits</dt><dd>{item.limitation}</dd></div></dl>
    </details>
  );
}

function nextAction(selected: SupportCase, workflow: Workflow) {
  if (selected.status === "RESOLVED") return "Nothing is needed. A new customer message reopens the case.";
  if (selected.status === "AUTO_HANDLED") return "Mark the case resolved, or add the customer's next message.";
  if (selected.status === "ESCALATED") return "Check the facts, then write a specialist reply.";
  if (selected.status === "FAILED") return "Start a new case with the same message.";
  return workflow.decision === "NEEDS_CLARIFICATION" ? "Review the question, then approve it or edit it." : "Review the draft, then approve, edit, reject or escalate it.";
}

export function Inspector({ selected, workflow, events, viewing, focus, onFocus, onViewCurrent }: {
  selected: SupportCase; workflow: Workflow | null; events: CaseEvent[]; viewing: number | null; focus: Focus | null; onFocus: (focus: Focus) => void; onViewCurrent: () => void;
}) {
  const [closed, setClosed] = useState<CardId[]>(["checks", "audit"]);
  const go = (card: CardId, evidence?: string) => onFocus({ card, evidence, at: Date.now() });
  const toggle = (card: CardId) => setClosed((current) => current.includes(card) ? current.filter((item) => item !== card) : [...current, card]);
  const card = (id: CardId) => ({ id, open: !closed.includes(id), onToggle: () => toggle(id) });
  useEffect(() => {
    if (!focus) return;
    setClosed((current) => current.filter((item) => item !== focus.card));
    const timer = window.setTimeout(() => {
      const node = (focus.evidence && document.getElementById(`evidence-${focus.evidence}`)) || document.getElementById(`card-${focus.card}`);
      const pane = node?.closest(".inspector-scroll");
      if (node && pane) pane.scrollTo({ top: pane.scrollTop + node.getBoundingClientRect().top - pane.getBoundingClientRect().top - 12, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }, 30);
    return () => window.clearTimeout(timer);
  }, [focus]);

  const factors = workflow?.decision_factors ?? [];
  const of = (kind: string) => factors.filter((factor) => factor.kind === kind);
  const rules = [...of("policy"), ...of("rule")];
  const checks = workflow?.validation_checks ?? [];
  const failed = checks.filter((check) => !check.passed).length;
  const changed = !!workflow && (!!workflow.corrections?.length || !!workflow.conflicts?.length || workflow.intent_changed);
  const source = (id: string) => go("evidence", id === `customer-turn-${workflow?.turn}` ? "customer-message" : id);
  return (
    <>
      <nav className="ins-nav" aria-label="Case details">{NAV.map(([id, label]) => <button key={id} data-card={id} onClick={() => go(id)}><i aria-hidden />{label}</button>)}</nav>
      <div className="inspector-scroll" tabIndex={0} role="region" aria-label="Decision details">
        {viewing !== null && <div className="note"><Info size={15} aria-hidden /><span>Showing how draft {viewing} was decided. It has since been replaced. <button className="link" onClick={onViewCurrent}>Back to current draft</button></span></div>}
        {!workflow && <Empty icon={<FileSearch size={20} />} title="No decision record"><p>This case was created before decision records were kept.</p></Empty>}
        {workflow && <>
          <Card {...card("decision")} title="Decision" icon={<GitBranch size={16} />}>
            <div className="verdict"><strong data-testid="decision-badge">{DECISIONS[workflow.decision].label}</strong><RiskMeter level={workflow.risk_level} /></div>
            <h3>Why this decision?</h3>
            <p>{workflow.decision_summary}</p>
            <ol className="reasons">
              <li><span className="reason-icon" aria-hidden><MessageSquareQuote size={14} /></span><div><strong>Observed</strong>{of("fact").length ? of("fact").map((factor, index) => <p key={index}>{factor.text} {factor.source_id && <button className="link" onClick={() => source(factor.source_id!)}>Source</button>}</p>) : <p className="muted">No specific facts were recognised.</p>}</div></li>
              <li data-reason="policy"><span className="reason-icon" aria-hidden><Scale size={14} /></span><div><strong>Policy and rules</strong>{rules.map((factor, index) => <p key={index}>{factor.text} {factor.source_id && <button className="link" onClick={() => source(factor.source_id!)}>View source</button>}</p>)}{!workflow.evidence.some((item) => item.source_type === "approved_policy") && <p className="muted">{NO_POLICY}</p>}</div></li>
              <li><span className="reason-icon" aria-hidden><CircleHelp size={14} /></span><div><strong>Uncertain</strong>{of("missing").map((factor, index) => <p key={index}>{factor.text}</p>)}<p className="muted">Issue score {Math.round(selected.intent_confidence * 100)}%. It is uncalibrated, so it is not a probability.</p></div></li>
              {viewing === null && <li className="reason-next"><span className="reason-icon" aria-hidden><ArrowRight size={14} /></span><div><strong>Next action</strong><p>{nextAction(selected, workflow)}</p></div></li>}
            </ol>
            {changed && <div className="changed"><h3>What changed in this conversation</h3><ul className="plain">{workflow.intent_changed && <li>Topic changed from {pretty(workflow.previous_intent ?? "unknown").toLowerCase()}</li>}{workflow.corrections?.map((item) => <li key={item}>{item}</li>)}{workflow.conflicts?.map((item) => <li key={item}>Conflict: {item}</li>)}</ul></div>}
            {viewing === null && <p className="priority-line">Priority: <PriorityBadge priority={selected.priority} /> <span className="muted">from risk and the customer&apos;s tone</span></p>}
          </Card>
          <Card {...card("evidence")} title="Evidence" icon={<BookOpenCheck size={16} />} summary={workflow.evidence.length}>
            {SOURCES.map(({ type, title, note, none }) => {
              const items = workflow.evidence.filter((item) => item.source_type === type);
              return <div className="source-group" key={type}><h3>{title} <span className="count">{items.length}</span></h3><p className="muted">{items.length ? note : none}</p>{items.map((item) => <EvidenceItem key={`${item.id}-${focus?.evidence === item.id}`} item={item} highlighted={focus?.evidence === item.id} />)}</div>;
            })}
          </Card>
          <Card {...card("plan")} title="Resolution plan" icon={<ListChecks size={16} />} summary={workflow.resolution_plan?.length ? `${workflow.resolution_plan.length} steps` : undefined}>
            {workflow.customer_goal && <p className="goal">Goal: {workflow.customer_goal}</p>}
            {workflow.resolution_plan?.length ? <ol className="plan">{workflow.resolution_plan.map((step, index) => <li key={index}><p>{step.action}</p><small><span className={`owner owner-${step.owner}`}>{step.owner === "reviewer" ? "Your team" : pretty(step.owner)}</span>{step.condition}</small></li>)}</ol> : <p className="muted">No plan was recorded.</p>}
          </Card>
          <Card {...card("timeline")} title="Agent timeline" icon={<WorkflowIcon size={16} />} summary={viewing === null ? time(selected.performance.total_ms) : undefined}>
            <p className="muted">Recorded when draft {viewing ?? selected.draft_revision} was made. Bars show each step&apos;s share of the time.</p>
            <CaseTimeline selected={selected} workflow={workflow} events={events} current={viewing === null} />
            <dl className="facts"><div><dt>Written by</dt><dd>{writer(workflow.model_version)}</dd></div><div><dt>Trace</dt><dd>{workflow.trace_id.slice(0, 12)} <CopyButton text={workflow.trace_id} /></dd></div></dl>
            {!!workflow.internal_notes?.length && <><h3>Internal notes</h3><ul className="plain">{workflow.internal_notes.map((note) => <li key={note}>{note}</li>)}</ul></>}
          </Card>
          <Card {...card("checks")} title="Reply checks" icon={<ShieldCheck size={16} />} summary={checks.length ? `${checks.length - failed} of ${checks.length} passed` : "None"}>
            {checks.length ? <><p className="muted">These catch known problems. They don&apos;t prove the reply is right.</p>
              <ul className="checks">{checks.map((check) => <li key={check.name} className={check.passed ? "" : "failed"}>{check.passed ? <CircleCheck size={14} aria-label="Passed" /> : <TriangleAlert size={14} aria-label="Failed" />}{check.detail}</li>)}</ul></> : <p className="muted">No automatic checks apply to this version, because a person edited it.</p>}
          </Card>
        </>}
        <Card {...card("audit")} title="Audit history" icon={<ScrollText size={16} />} summary={events.length || undefined}>
          {events.length ? <ol className="audit">{[...events].reverse().map((event, index) => {
            const data = event.metadata ?? {};
            const revision = data.new_revision ?? data.draft_revision;
            return <li key={index}><strong>{EVENT_LABELS[event.event_type] ?? pretty(event.event_type)}</strong><small>{event.actor} · {clock(event.created_at)}{revision ? ` · draft ${revision}` : ""}</small>{typeof data.reason === "string" && <p>{/^[a-z_]+$/.test(data.reason) ? pretty(data.reason) : data.reason}</p>}</li>;
          })}</ol> : <p className="muted">No events recorded.</p>}
        </Card>
      </div>
    </>
  );
}

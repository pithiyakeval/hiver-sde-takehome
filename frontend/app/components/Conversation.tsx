"use client";

import { useState } from "react";
import { BookOpenCheck, CheckCheck, Check, CircleX, Headset, History, MessageCircle, Pencil, TriangleAlert, UserRound } from "lucide-react";
import { clock, DECISIONS, hour, Message, SupportCase, writer } from "../lib/support";
import { OrbitMark } from "./Shell";
import { CopyButton, Dialog, StatusBadge } from "./ui";

export type Editing = { mode: "draft" | "specialist"; text: string; revision: number; verified?: boolean };
/** One wording for each kind of text, so a draft is never mistaken for something that was sent. */
export function messageLabel(message: Message): { who: string; tag: string } {
  if (message.kind === "CUSTOMER") return { who: "Customer", tag: message.provenance === "synthetic_customer" ? "Simulated" : "Entered here" };
  if (message.kind === "APPROVED_REPLY") return { who: `Approved reply (draft ${message.draft_revision})`, tag: "Not sent" };
  if (message.kind === "SPECIALIST_REPLY") return { who: "Specialist reply", tag: "Not sent" };
  return { who: message.provenance === "reviewer_edit" ? "Draft edited by your team" : "Agent draft", tag: "Not sent" };
}
export function threadOf(selected: SupportCase, messages: Message[]): Message[] {
  return messages.length ? messages : [
    { id: "customer", sequence: 1, kind: "CUSTOMER", provenance: "customer", content: selected.customer_message, draft_revision: null, created_at: selected.created_at ?? "" },
    { id: "draft", sequence: 2, kind: "AGENT_DRAFT", provenance: "agent_proposal", content: selected.draft_response, draft_revision: selected.draft_revision, created_at: selected.created_at ?? "", workflow: selected.workflow },
  ];
}

type Props = {
  selected: SupportCase; messages: Message[]; canReview: boolean; busy: boolean; editing: Editing | null; onEditing: (editing: Editing | null) => void; onView: (revision: number) => void; onCite: (id: string) => void;
  onApprove: () => void; onReject: (reason: string) => Promise<boolean>; onEscalate: () => void; onResolve: () => void; onSaveDraft: (text: string) => Promise<boolean>; onSpecialistReply: (text: string) => Promise<boolean>;
};

export function Conversation({ selected, messages, canReview, busy, editing, onEditing, onView, onCite, onApprove, onReject, onEscalate, onResolve, onSaveDraft, onSpecialistReply }: Props) {
  const [dialog, setDialog] = useState<"reject" | "history" | null>(null);
  const [reason, setReason] = useState("");
  const review = selected.status === "READY_FOR_REVIEW";
  const escalated = selected.status === "ESCALATED";
  const turns = threadOf(selected, messages);
  const drafts = turns.filter((message) => message.kind !== "CUSTOMER");
  const workflow = selected.workflow;
  const draftEdit = review && canReview && editing?.mode === "draft" ? editing : null;
  const specialist = escalated && canReview && editing?.mode === "specialist" ? editing : null;
  const cited = (workflow?.evidence ?? []).filter((item) => item.source_type === "approved_policy" && item.cited);
  const day = (value: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`).toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
  const behind = editing && editing.revision !== selected.draft_revision && <p className="note" role="status"><TriangleAlert size={15} aria-hidden /><span>Draft {selected.draft_revision} replaced the one you were writing from. Check your text before saving.</span></p>;

  const renderTurn = (message: Message) => {
    const when = message.created_at && <time dateTime={message.created_at} title={clock(message.created_at)}>{hour(message.created_at)}</time>;
    const { who, tag } = messageLabel(message);
    if (message.kind === "CUSTOMER") return (
      <li className="row row-customer" key={message.id} data-kind={message.kind}><span className="avatar avatar-customer" aria-hidden><UserRound size={16} /></span>
        <div className="row-body"><div className="row-name"><strong>{who}</strong><span className="tag">{tag}</span>{when}</div><div className="bubble">{message.content}</div></div></li>
    );
    if (message.kind === "APPROVED_REPLY" || message.kind === "SPECIALIST_REPLY") return (
      <li className="row row-human" key={message.id} data-kind={message.kind}><span className="avatar avatar-human" aria-hidden><Headset size={15} /></span>
        <div className="row-body"><div className="row-name"><strong>{who}</strong><span className="tag">{tag}</span>{message.actor && <span>{message.actor}</span>}{when}</div><div className="bubble bubble-human">{message.content}</div></div></li>
    );
    if (message.draft_revision !== selected.draft_revision) return (
      <li className="old-draft" key={message.id} data-kind={message.kind}><details><summary><History size={13} aria-hidden /> Draft {message.draft_revision}, replaced {when}</summary><p>{message.content}</p>{message.workflow && <button className="link" onClick={() => onView(message.draft_revision!)}>See how this was decided</button>}</details></li>
    );
    return (
      <li className="row row-agent" key={message.id} data-kind={message.kind}><span className="avatar avatar-agent" aria-hidden><OrbitMark size={18} /></span>
        <div className="row-body">
          <div className="row-name"><strong>{who}</strong><span className="tag">{tag}</span>{when}</div>
          {workflow?.degraded && <div className="note tone-warning" role="status"><TriangleAlert size={16} aria-hidden /><span><strong>{workflow.degraded_reason === "model_unavailable" ? "The language model is unavailable." : "The model's draft was rejected."}</strong> This text comes from approved policy, not the model. A person needs to review it.</span></div>}
          <article className={`draft-card ${review ? "needs-review" : ""}`} aria-label={`Draft ${selected.draft_revision}`}>
            <header><strong className="draft-number">Draft {selected.draft_revision}</strong>{workflow && <span className={`badge tone-${DECISIONS[workflow.decision].tone}`}>{DECISIONS[workflow.decision].label}</span>}<span data-testid="case-status"><StatusBadge status={selected.status} /></span></header>
            {draftEdit ? <>
              {behind}
              <label className="field-label" htmlFor="draft-editor">Edit draft reply</label>
              <textarea id="draft-editor" className="editor" autoFocus value={draftEdit.text} maxLength={5000} onChange={(event) => onEditing({ ...draftEdit, text: event.target.value })} />
              <p className="hint">Saving makes draft {selected.draft_revision + 1}. You approve it separately.</p>
              <div className="actions"><button className="btn btn-primary" disabled={busy || !draftEdit.text.trim() || draftEdit.text.trim() === selected.draft_response} onClick={async () => { if (await onSaveDraft(draftEdit.text.trim())) onEditing(null); }}>Save revision</button><button className="btn" onClick={() => onEditing(null)}>Cancel</button></div>
            </> : <>
              {review && canReview && <p className="hint">This is the exact text you would approve.</p>}
              <p className="reply-text">{selected.draft_response || "No reply was drafted. A person should answer this customer."}</p>
              {!!cited.length && <div className="citations"><span><BookOpenCheck size={14} aria-hidden />{message.provenance === "reviewer_edit" ? "Policy behind the agent's draft" : "Based on"}</span>{cited.map((item) => <button key={item.id} onClick={() => onCite(item.id)} title={item.summary}><b>{item.id}</b>{item.title}</button>)}</div>}
              <div className="card-tools"><span>{message.provenance === "reviewer_edit" ? `Edited by ${message.actor ?? "your team"}` : writer(workflow?.model_version)}</span><button className="btn btn-quiet btn-small" onClick={() => setDialog("history")}><History size={14} aria-hidden /> Revision history</button><CopyButton text={selected.draft_response} /></div>
            </>}
            {specialist && (
              <form className="specialist" onSubmit={async (event) => { event.preventDefault(); if (await onSpecialistReply(specialist.text.trim())) onEditing(null); }}>
                {behind}
                <label className="field-label" htmlFor="specialist-reply">Specialist reply</label>
                <textarea id="specialist-reply" className="editor" autoFocus value={specialist.text} maxLength={5000} onChange={(event) => onEditing({ ...specialist, text: event.target.value, verified: false })} />
                <label className="confirm"><input type="checkbox" checked={!!specialist.verified} onChange={(event) => onEditing({ ...specialist, verified: event.target.checked })} /> I checked the facts in this reply</label>
                <div className="actions"><button className="btn btn-primary" disabled={busy || !specialist.verified || !specialist.text.trim()}>Save reply</button><button type="button" className="btn" onClick={() => onEditing(null)}>Cancel</button></div>
              </form>
            )}
            {canReview && !draftEdit && !specialist && selected.status !== "FAILED" && <div className="actions decision-actions">
              {review && <>
                <button className="btn btn-primary" disabled={busy || !selected.draft_response} onClick={onApprove}><Check size={16} aria-hidden /> Approve draft {selected.draft_revision}</button>
                <button className="btn" disabled={busy} onClick={() => onEditing({ mode: "draft", text: selected.draft_response, revision: selected.draft_revision })}><Pencil size={15} aria-hidden /> Edit draft</button>
                <button className="btn btn-danger" disabled={busy} onClick={() => setDialog("reject")}><CircleX size={15} aria-hidden /> Reject</button>
                <button className="btn" disabled={busy} onClick={onEscalate}><Headset size={15} aria-hidden /> Escalate</button>
              </>}
              {escalated && <button className="btn btn-primary" onClick={() => onEditing({ mode: "specialist", text: selected.draft_response, revision: selected.draft_revision })}><MessageCircle size={15} aria-hidden /> Write specialist reply</button>}
              {(escalated || selected.status === "AUTO_HANDLED") && <button className={`btn ${escalated ? "" : "btn-primary"}`} disabled={busy} onClick={onResolve}><CheckCheck size={16} aria-hidden /> Mark resolved</button>}
              {selected.status === "RESOLVED" && <span className="resolved"><CheckCheck size={16} aria-hidden /> Case resolved. A new customer message reopens it.</span>}
            </div>}
          </article>
        </div>
      </li>
    );
  };

  return (
    <>
      <ol className="thread" aria-label="Conversation">
        {turns.flatMap((message, index) => {
          const starts = message.created_at && (index === 0 || !turns[index - 1].created_at || day(turns[index - 1].created_at) !== day(message.created_at));
          const row = renderTurn(message);
          return starts ? [<li className="day" key={`day-${message.id}`} aria-hidden><span>{day(message.created_at)}</span></li>, row] : [row];
        })}
      </ol>
      {dialog === "reject" && <Dialog title={`Reject draft ${selected.draft_revision}?`} onClose={() => setDialog(null)}>
        <form onSubmit={async (event) => { event.preventDefault(); const ok = await onReject(reason.trim()); setDialog(null); if (ok) setReason(""); }}>
          <p>The case goes to a specialist, and your reason is kept in the audit history.</p>
          <label className="field-label" htmlFor="reject-reason">What is wrong with this draft?</label>
          <textarea id="reject-reason" className="editor" autoFocus value={reason} minLength={3} maxLength={500} onChange={(event) => setReason(event.target.value)} />
          <div className="actions actions-end"><button type="button" className="btn" onClick={() => setDialog(null)}>Cancel</button><button className="btn btn-danger-solid" disabled={busy || reason.trim().length < 3}>Reject draft</button></div>
        </form>
      </Dialog>}
      {dialog === "history" && <Dialog title="Revision history" wide onClose={() => setDialog(null)}>
        <ol className="revisions">{[...drafts].reverse().map((message) => {
          const label = messageLabel(message);
          const current = message.kind === "AGENT_DRAFT" && message.draft_revision === selected.draft_revision;
          return <li key={message.id}><header><strong>{label.who.startsWith("Approved") || message.kind === "SPECIALIST_REPLY" ? label.who : `Draft ${message.draft_revision}: ${message.provenance === "reviewer_edit" ? "edited by your team" : "written by the agent"}`}</strong>{current && <span className="badge tone-indigo">Current</span>}<small>{message.actor ? `${message.actor} · ` : ""}{message.created_at && clock(message.created_at)}</small></header><p className="reply-text">{message.content}</p>{!current && message.workflow && <button className="link" onClick={() => { setDialog(null); onView(message.draft_revision!); }}>See how this was decided</button>}</li>;
        })}</ol>
      </Dialog>}
    </>
  );
}

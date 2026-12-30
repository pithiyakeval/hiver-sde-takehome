"use client";

import { Ref, useEffect, useRef, useState } from "react";
import { ArrowUp, BookOpenCheck, CircleStop, FileText, Lightbulb, Maximize2, MessageSquareReply, Minimize2, Scale, TriangleAlert, X } from "lucide-react";
import { API, api, ApiError, clock, CopilotAnswer, CopilotCommand, Diagnostics, Message, SupportCase } from "../lib/support";
import { messageLabel, threadOf } from "./Conversation";
import { connection, OrbitMark } from "./Shell";
import { CopyButton } from "./ui";

type Ask = { command: CopilotCommand } | { question: string };
type Entry = { id: number; at: string; role: "you" | "copilot" | "problem"; text: string; answer?: CopilotAnswer; retry?: Ask };
const PROMPTS: { command: CopilotCommand; label: string; icon: typeof FileText }[] = [
  { command: "summarize", label: "Summarize this case", icon: FileText }, { command: "draft_reply", label: "Draft a polite response", icon: MessageSquareReply },
  { command: "explain_escalation", label: "Explain escalation", icon: Scale }, { command: "find_policy", label: "Find relevant policy", icon: BookOpenCheck },
  { command: "next_step", label: "Suggest next step", icon: Lightbulb },
];
const answeredBy = (name: string) => name === "case_record" ? "From the case record" : name === "policy_composer" ? "From approved policy, no language model" : `Written by ${name}`;

export function Copilot({ open, onOpen, floating, phone, selected, messages, diagnostics, canReview, editingText, onUse }: {
  open: boolean; onOpen: (open: boolean) => void; floating: boolean; phone: boolean; selected: SupportCase | null; messages: Message[]; diagnostics: Diagnostics | null; canReview: boolean; editingText: string | null; onUse: (text: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [view, setView] = useState<"assistant" | "conversation">("assistant");
  const [threads, setThreads] = useState<Record<string, Entry[]>>({});
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<{ caseId: string; drafting: boolean } | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController | null>(null);
  const nextId = useRef(0);
  const modal = expanded || phone;
  const caseId = selected?.case_id;
  const entries = caseId ? threads[caseId] ?? [] : [];
  const busyHere = !!busy && busy.caseId === caseId;
  const status = connection(diagnostics);

  // Docked is non-modal, so the case stays usable. Expanded and phone views are modal and trap focus.
  useEffect(() => {
    const element = dialog.current;
    if (!element || !open) return;
    if (modal) element.showModal(); else element.show();
    composer.current?.focus();
    return () => element.close();
  }, [open, modal]);
  useEffect(() => { scroller.current?.scrollTo({ top: 1e6 }); }, [entries.length, busyHere, view, open]);
  useEffect(() => () => abort.current?.abort(), []);

  function close() {
    onOpen(false);
    window.setTimeout(() => (launcher.current ?? document.getElementById("open-copilot"))?.focus(), 0);
  }
  const add = (id: string, entry: Omit<Entry, "id" | "at">) => setThreads((current) => ({ ...current, [id]: [...(current[id] ?? []), { ...entry, id: ++nextId.current, at: new Date().toISOString() }] }));

  async function ask(request: Ask, label: string | null) {
    if (!caseId || busy) return;
    const controller = new AbortController();
    abort.current = controller;
    setView("assistant");
    setBusy({ caseId, drafting: "command" in request ? request.command === "draft_reply" : /draft|write|reply|respon/i.test(request.question) });
    if (label) add(caseId, { role: "you", text: label });
    try {
      const answer = await api<CopilotAnswer>(`${API}/cases/${encodeURIComponent(caseId)}/copilot`, { method: "POST", body: JSON.stringify(request), signal: controller.signal });
      add(caseId, { role: "copilot", text: answer.text, answer });
    } catch (cause) {
      if (controller.signal.aborted) add(caseId, { role: "problem", text: "Stopped. The case was not changed.", retry: request });
      else {
        const error = cause as ApiError;
        // Copilot requests never change a case, so asking again is always safe.
        add(caseId, { role: "problem", text: `${error.message}${error.reference ? ` Reference: ${error.reference}` : ""}`, retry: error.retryable ? request : undefined });
      }
    } finally {
      abort.current = null;
      setBusy(null);
    }
  }
  function submit() {
    const question = text.trim();
    if (!question || !caseId || busy) return;
    setText("");
    ask({ question }, question);
  }
  const usable = canReview && (selected?.status === "READY_FOR_REVIEW" || selected?.status === "ESCALATED");

  return (
    <>
      {floating && !open && <CopilotOrb buttonRef={launcher} onClick={() => onOpen(true)} />}
      {open && (
        <dialog ref={dialog} className={`copilot ${modal ? "is-modal" : "is-docked"} ${expanded && !phone ? "is-expanded" : ""}`} aria-labelledby="copilot-title"
          onCancel={(event) => { event.preventDefault(); close(); }} onKeyDown={(event) => { if (event.key === "Escape" && !modal) { event.stopPropagation(); close(); } }}>
          <header className="copilot-head">
            <span className="copilot-avatar" aria-hidden><OrbitMark size={21} /></span>
            <div className="grow"><h2 id="copilot-title">Hiver Copilot</h2><p className={`copilot-status tone-${status.tone}`}><span className="badge-dot" aria-hidden />{status.model}</p></div>
            {!phone && <button className="icon-btn" aria-label={expanded ? "Dock Copilot" : "Expand Copilot"} onClick={() => setExpanded(!expanded)}>{expanded ? <Minimize2 size={17} /> : <Maximize2 size={17} />}</button>}
            <button className="icon-btn" aria-label="Close Copilot" onClick={close}><X size={18} /></button>
          </header>
          <div className="copilot-context">
            <span className="grow">{selected ? <>About <strong>{selected.case_id}</strong></> : "No case is open"}</span>
            {selected && <div className="segmented" role="group" aria-label="Copilot view">{(["assistant", "conversation"] as const).map((id) => <button key={id} aria-pressed={view === id} onClick={() => setView(id)}>{id === "assistant" ? "Assistant" : "Conversation"}</button>)}</div>}
          </div>
          <div className="copilot-scroll" ref={scroller} tabIndex={0} role="log" aria-label={view === "assistant" ? "Copilot messages" : "Case conversation"}>
            {!selected ? <div className="copilot-intro"><span className="copilot-avatar big" aria-hidden><OrbitMark size={30} /></span><h3>Open a case first</h3><p>Copilot answers from one case at a time. It can&apos;t send, approve or resolve anything.</p></div>
              : view === "conversation" ? <>
                {threadOf(selected, messages).map((message) => { const label = messageLabel(message); return (
                  <div key={message.id} className={`chat ${message.kind === "CUSTOMER" ? "chat-left" : "chat-right"} chat-${message.kind.toLowerCase()}`}><div className="chat-meta"><strong>{label.who}</strong><span className="tag">{label.tag}</span></div><div className="chat-bubble">{message.content}</div><time>{message.created_at && clock(message.created_at)}</time></div>
                ); })}
                <p className="copilot-foot">This workspace can&apos;t send messages, so no reply here has reached a customer.</p>
              </> : <>
                {!entries.length && <div className="copilot-intro"><span className="copilot-avatar big" aria-hidden><OrbitMark size={30} /></span><h3>How can I help with this case?</h3><p>Answers come from the saved case. Only drafting a reply runs the agent again.</p></div>}
                {entries.map((entry) => entry.role === "you" ? <div key={entry.id} className="chat chat-right"><div className="chat-bubble">{entry.text}</div><time>{clock(entry.at)}</time></div>
                  : entry.role === "problem" ? <div key={entry.id} className="chat chat-left chat-problem"><div className="chat-bubble" role="alert"><TriangleAlert size={15} aria-hidden /> {entry.text}{entry.retry && <button className="btn btn-small" disabled={!!busy} onClick={() => ask(entry.retry!, null)}>Try again</button>}</div></div>
                  : <CopilotMessage key={entry.id} entry={entry} selected={selected} usable={usable} editingText={editingText} onUse={onUse} />)}
                {busyHere && <div className="chat chat-left" role="status"><div className="chat-bubble typing"><i aria-hidden /><i aria-hidden /><i aria-hidden /><span>{busy.drafting ? "Drafting a reply" : "Reading the case"}</span></div></div>}
              </>}
          </div>
          {selected && view === "assistant" && <div className="copilot-prompts" role="group" aria-label="Suggested questions">
            {PROMPTS.map(({ command, label, icon: Icon }) => <button key={command} disabled={!!busy || (command === "draft_reply" && !canReview)} title={command === "draft_reply" && !canReview ? "Needs the reviewer role" : undefined} onClick={() => ask({ command }, label)}><Icon size={14} aria-hidden />{label}</button>)}
          </div>}
          {view === "assistant" && <form className="copilot-composer" onSubmit={(event) => { event.preventDefault(); submit(); }}>
            <textarea ref={composer} aria-label="Ask Copilot" rows={1} placeholder={selected ? "Ask about this case" : "Open a case to ask about it"} value={text} disabled={!selected} maxLength={500} onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }} />
            {busyHere ? <button type="button" className="round-btn" aria-label="Stop" onClick={() => abort.current?.abort()}><CircleStop size={18} /></button> : <button className="round-btn" aria-label="Ask" disabled={!selected || !text.trim() || !!busy}><ArrowUp size={18} /></button>}
            <p>Enter to ask, Shift+Enter for a new line. This chat clears when you reload.</p>
          </form>}
        </dialog>
      )}
    </>
  );
}

export function CopilotOrb({ buttonRef, onClick, id }: { buttonRef?: Ref<HTMLButtonElement>; onClick: () => void; id?: string }) {
  return (
    <button ref={buttonRef} id={id} className="copilot-launcher" aria-label="Open Hiver Copilot" aria-haspopup="dialog" onClick={onClick}>
      <span className="orb-label" aria-hidden>Ask Copilot</span>
      <span className="orb" aria-hidden><span className="halo" /><span className="halo halo-late" /><span className="orb-ring" /><span className="orb-core"><OrbitMark size={32} /></span></span>
    </button>
  );
}

function CopilotMessage({ entry, selected, usable, editingText, onUse }: { entry: Entry; selected: SupportCase; usable: boolean; editingText: string | null; onUse: (text: string) => void }) {
  const answer = entry.answer!;
  const suggestion = answer.suggestion;
  const stale = answer.draft_revision !== selected.draft_revision;
  return (
    <div className="chat chat-left" data-supported={answer.supported}>
      <div className="chat-bubble">{entry.text}
        {suggestion && <div className="suggestion"><div className="chat-meta"><strong>Suggested reply</strong><span className="tag">Not saved</span></div><p>{suggestion.reply}</p>
          {!!suggestion.failed_checks.length && <p className="suggestion-warning"><TriangleAlert size={14} aria-hidden /> Check before using: {suggestion.failed_checks.join("; ")}</p>}
          <div className="actions">{stale ? <small>The case has changed since this was written.</small> : usable ? <button className="btn btn-primary btn-small" onClick={() => onUse(suggestion.reply)}>{editingText !== null && editingText.trim() !== selected.draft_response ? "Replace my edit" : "Use in editor"}</button> : <small>This case isn&apos;t open for editing.</small>}<CopyButton text={suggestion.reply} /></div></div>}
        {!!answer.sources.length && <div className="chips" aria-label="Sources">{answer.sources.map((source) => <details key={source.id} className="chip"><summary>{source.id} · {source.title}</summary><p>{source.excerpt}<small>{source.version ? `Version ${source.version}. ` : ""}{source.cited ? "Used in the reply." : "Not used in the reply."}</small></p></details>)}</div>}
      </div>
      <div className="chat-foot"><span>{answeredBy(answer.answered_by)}</span><time>{clock(entry.at)}</time>{!suggestion && <CopyButton text={entry.text} />}</div>
    </div>
  );
}

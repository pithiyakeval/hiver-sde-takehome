"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check, CirclePlay, Download, List, PanelRight, Send, UserRound, X } from "lucide-react";
import { ActivityPage, CasesPage, Dashboard, ListQuery, SettingsPage } from "./components/Pages";
import { Conversation, Editing } from "./components/Conversation";
import { CaseHeader } from "./components/CaseHeader";
import { Copilot, CopilotOrb } from "./components/Copilot";
import { EvaluationPage } from "./components/EvaluationPage";
import { Focus, Inspector } from "./components/Inspector";
import { OrbitMark, Sidebar, TopBar, VERSION, View } from "./components/Shell";
import { LiveStages } from "./components/StageTimeline";
import { CaseList, Sheet } from "./components/Workspace";
import { CopyButton, Empty, Failure, FailureBanner, Skeleton, Toasts, useViewport } from "./components/ui";
import { Guide } from "./lib/guides";
import { Activity, API, api, ApiError, CaseEvent, CaseSummary, caseTitle, Diagnostics, Identity, Message, Overview, pretty, Stage, STAGE_LABELS, STAGES, Status, submit, SupportCase } from "./lib/support";

const EXAMPLES = [
  { label: "Account access", text: "I cannot sign in to my sample account." },
  { label: "Order status", text: "Where can I see the latest status of my fictional order?" },
  { label: "Missing delivery", text: "The demo tracking page says delivered but I did not get the package." },
  { label: "Refund follow-up", text: "When should the refund for my test return appear?" },
];
const NEW = "new";
const PAGE = 30;
const ALL: ListQuery = { q: "", status: "", intent: "", sort: "updated" };
const pendingStages = (): Stage[] => STAGES.map((name) => ({ name, status: "pending", outcome: "", duration_ms: 0 }));
const asApiError = (cause: unknown) => cause instanceof ApiError ? cause : new ApiError("Something went wrong in this page. Reload it and try again.", "PAGE_ERROR", true, null, null);
const without = <T,>(record: Record<string, T>, id: string) => { const next = { ...record }; delete next[id]; return next; };
function remember(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* Private browsing: the choice lasts until reload. */ } }

export default function Home() {
  const viewport = useViewport();
  const [identity, setIdentity] = useState<Identity | null | undefined>(undefined);
  const [token, setToken] = useState("");
  const [loginError, setLoginError] = useState("");
  const [theme, setTheme] = useState("light");
  const [collapsed, setCollapsed] = useState(false);
  const [menu, setMenu] = useState(false);
  const [page, setPage] = useState<View>("dashboard");
  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [attention, setAttention] = useState<CaseSummary[]>([]);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [homeLoading, setHomeLoading] = useState(true);
  const [query, setQuery] = useState<ListQuery>(ALL);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [hasMore, setHasMore] = useState(false);
  const [selected, setSelected] = useState<SupportCase | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [events, setEvents] = useState<CaseEvent[]>([]);
  const [viewing, setViewing] = useState<number | null>(null);
  const [caseLoading, setCaseLoading] = useState(false);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [edits, setEdits] = useState<Record<string, Editing>>({});
  const [running, setRunning] = useState<{ key: string; text: string; target: string } | null>(null);
  const [stages, setStages] = useState<Stage[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [pane, setPane] = useState<"list" | "conversation" | "details">("conversation");
  const [showDetails, setShowDetails] = useState(true);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [inboxClosed, setInboxClosed] = useState(false);
  const [copilot, setCopilot] = useState(false);
  const [guide, setGuide] = useState<{ guide: Guide; caseId: string | null } | null>(null);
  const [toasts, setToasts] = useState<{ id: number; text: string }[]>([]);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  // One key per message per case, kept until it succeeds, so a retry can never create a duplicate.
  const requestKeys = useRef<Record<string, { text: string; key: string }>>({});
  const view = useRef(NEW);
  const listRequest = useRef(0);
  const currentQuery = useRef(query);
  currentQuery.current = query;

  const target = selected?.case_id ?? NEW;
  const input = inputs[target] ?? "";
  const setInput = (text: string, id = target) => setInputs((current) => ({ ...current, [id]: text }));
  const canReview = identity?.role !== "viewer";
  const editing = edits[target] ?? null;
  const setEditing = (next: Editing | null) => setEdits((current) => next ? { ...current, [target]: next } : without(current, target));

  const toast = useCallback((text: string) => {
    const id = Date.now() + Math.random();
    setToasts([{ id, text }]); // Only the latest: an older one may no longer be true.
    window.setTimeout(() => setToasts((current) => current.filter((item) => item.id !== id)), 5000);
  }, []);
  const show = useCallback((id: string) => {
    view.current = id;
    window.history.replaceState(null, "", id === NEW ? window.location.pathname : `?case=${encodeURIComponent(id)}`);
  }, []);

  const loadList = useCallback(async (offset = 0) => {
    const request = ++listRequest.current;
    const { q, status, intent, sort } = currentQuery.current;
    const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset), sort });
    if (q.trim()) params.set("q", q.trim());
    if (status) params.set("status", status);
    if (intent) params.set("intent", intent);
    try {
      const next = await api<CaseSummary[]>(`${API}/cases?${params}`);
      if (request !== listRequest.current) return;
      setCases((current) => offset ? [...current, ...next.filter((item) => !current.some((known) => known.case_id === item.case_id))] : next);
      setHasMore(next.length === PAGE);
    } finally {
      if (request === listRequest.current) setListLoading(false);
    }
  }, []);
  const refresh = useCallback(async () => {
    try {
      const [summary, pending, escalated, recent] = await Promise.all([
        api<Overview>(`${API}/overview`), api<CaseSummary[]>(`${API}/cases?limit=20&sort=updated&status=READY_FOR_REVIEW`),
        api<CaseSummary[]>(`${API}/cases?limit=20&sort=updated&status=ESCALATED`), api<Activity[]>(`${API}/activity?limit=8`), loadList(),
      ]);
      setOverview(summary);
      setAttention([...pending, ...escalated]);
      setActivity(recent);
      setHomeLoading(false);
    } catch (cause) {
      setFailure((current) => current ?? { error: asApiError(cause), retry: () => { setFailure(null); refresh(); } });
    }
  }, [loadList]);
  const refreshStatus = useCallback(() => {
    setDiagnostics(null);
    fetch("/api/status", { cache: "no-store" }).then((response) => response.json()).then(setDiagnostics)
      .catch(() => setDiagnostics({ ready: false, database: "unavailable", retrieval_corpus: "unavailable", model: "unavailable", model_name: "unknown", model_latency_ms: null }));
  }, []);

  const openCase = useCallback(async (id: string, onLoaded?: () => void) => {
    show(id);
    setFailure(null);
    setCaseLoading(true);
    // Never leave another customer's conversation on screen while this one loads.
    setSelected((current) => current?.case_id === id ? current : null);
    setPane("conversation");
    setFocus(null);
    setPage("workspace");
    const path = `${API}/cases/${encodeURIComponent(id)}`;
    try {
      const [details, thread, history] = await Promise.all([api<SupportCase>(path), api<Message[]>(`${path}/messages`), api<CaseEvent[]>(`${path}/events`)]);
      if (view.current !== id) return;
      setSelected(details);
      setMessages(thread);
      setEvents(history);
      setViewing(null);
      onLoaded?.();
    } catch (cause) {
      if (view.current === id) setFailure({ error: asApiError(cause), retry: () => openCase(id) });
    } finally {
      if (view.current === id) setCaseLoading(false);
    }
  }, [show]);

  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "midnight" ? "midnight" : "light");
    try { setCollapsed(localStorage.getItem("hiver-sidebar") === "collapsed"); setInboxClosed(localStorage.getItem("hiver-inbox") === "collapsed"); } catch { /* Defaults apply. */ }
    fetch("/api/session", { cache: "no-store" }).then(async (response) => {
      if (!response.ok) { setIdentity(null); return; }
      const data = await response.json();
      setIdentity({ id: data.id, workspace_id: data.workspace_id, role: data.role || "reviewer" });
    }).catch(() => setIdentity(null));
  }, []);
  useEffect(() => {
    if (!identity) return;
    refresh();
    refreshStatus();
    const saved = new URLSearchParams(window.location.search).get("case");
    if (saved) openCase(saved);
  }, [identity, refresh, refreshStatus, openCase]);
  const firstQuery = useRef(true);
  useEffect(() => {
    if (firstQuery.current) { firstQuery.current = false; return; }
    setListLoading(true);
    const timer = window.setTimeout(() => loadList().catch((cause) => setFailure({ error: asApiError(cause), retry: () => { setFailure(null); loadList().catch(() => undefined); } })), 200);
    return () => window.clearTimeout(timer);
  }, [query, loadList]);
  const latest = messages.at(-1)?.id;
  useEffect(() => { if (page === "workspace" && (latest || running)) {
    const box = scroller.current;
    // Start at the latest customer message, so the question is never hidden above its answer.
    const turn = running ? null : [...(box?.querySelectorAll<HTMLElement>('[data-kind="CUSTOMER"]') ?? [])].at(-1);
    box?.scrollTo({ top: turn ? box.scrollTop + turn.getBoundingClientRect().top - box.getBoundingClientRect().top - 58 : 1e6 });
  } }, [latest, running, page, selected?.case_id]);

  // Stage states come from the server while a request runs. Nothing here is estimated.
  const runningKey = running?.key;
  useEffect(() => {
    if (!runningKey) return;
    let stopped = false;
    setStages(pendingStages());
    (async () => {
      while (!stopped) {
        const next = await api<Stage[]>(`${API}/progress/${runningKey}`).catch(() => null);
        if (!stopped && next?.length) setStages(next);
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
    })();
    return () => { stopped = true; };
  }, [runningKey]);

  async function signIn(event: FormEvent) {
    event.preventDefault();
    setLoginError("");
    const response = await fetch("/api/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) }).catch(() => null);
    if (!response?.ok) { setLoginError("That operator token could not be verified."); return; }
    const data = await response.json();
    setToken("");
    setIdentity({ id: data.id, workspace_id: data.workspace_id, role: data.role || "reviewer" });
  }

  async function send(id = target, message = input) {
    const text = message.trim();
    if (!text || running) return;
    const known = requestKeys.current[id];
    const request = known?.text === text ? known : { text, key: crypto.randomUUID() };
    requestKeys.current[id] = request;
    setRunning({ key: request.key, text, target: id });
    setFailure(null);
    try {
      const result = id === NEW
        ? await submit<SupportCase>(`${API}/analyze`, request.key, { customer_message: text })
        : await submit<SupportCase>(`${API}/cases/${encodeURIComponent(id)}/turns`, request.key, { customer_message: text, expected_revision: selected?.draft_revision });
      delete requestKeys.current[id];
      setInput("", id);
      if (id === NEW) setGuide((current) => current && !current.caseId ? { ...current, caseId: result.case_id } : current);
      // The live block goes away in the same update that shows the saved turn, so no message appears twice.
      if (view.current === id) await openCase(result.case_id, () => setRunning(null));
      else toast(`${result.case_id} is ready.`);
      await refresh();
    } catch (cause) {
      const error = asApiError(cause);
      if (error.code === "IDEMPOTENCY_KEY_REUSED") delete requestKeys.current[id];
      setInput(text, id);
      if (view.current === id) setFailure({ error, reload: error.code === "CASE_CHANGED" ? () => openCase(id) : undefined, retry: error.retryable ? () => send(id, text) : undefined });
      else toast("A message could not be analyzed. Its text is still in that case.");
    } finally {
      setRunning(null);
    }
  }

  async function change(action: string, method: "POST" | "PATCH", body: unknown, done: string): Promise<boolean> {
    if (!selected || busy) return false;
    const id = selected.case_id;
    setBusy(true);
    setFailure(null);
    try {
      await api(`${API}/cases/${encodeURIComponent(id)}/${action}`, { method, body: body === undefined ? undefined : JSON.stringify(body) });
      if (view.current === id) await openCase(id);
      toast(done);
      await refresh();
      return true;
    } catch (cause) {
      const error = asApiError(cause);
      if (view.current === id) setFailure({ error, reload: () => openCase(id) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  function exportCase() {
    if (!selected) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify({ case: selected, conversation: messages, audit_events: events }, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${selected.case_id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }
  function newCase(started: Guide | null = null) {
    show(NEW);
    setSelected(null);
    setMessages([]);
    setEvents([]);
    setViewing(null);
    setCaseLoading(false);
    setFailure(null);
    setPane("conversation");
    setPage("workspace");
    setMenu(false);
    setGuide(started && { guide: started, caseId: null });
    if (started) setInput(started.first, NEW);
    window.setTimeout(() => textarea.current?.focus(), 0);
  }
  function chooseTheme(next: string) {
    setTheme(next);
    remember("hiver-theme", next);
    if (next === "midnight") document.documentElement.dataset.theme = "midnight"; else delete document.documentElement.dataset.theme;
  }
  function go(next: View) {
    setPage(next);
    setMenu(false);
    setFailure(null);
    if (next === "dashboard" || next === "cases") refresh();
    if (next === "settings") refreshStatus();
  }

  if (identity === undefined) return <main className="gate"><span role="status">Opening workspace…</span></main>;
  if (identity === null) return (
    <main className="gate"><form className="card gate-card" onSubmit={signIn}>
      <span className="brand-mark big"><OrbitMark size={28} /></span><h1>Sign in to Hiver Studio</h1><p className="muted">{VERSION}</p><p>Enter your operator token to open the synthetic support workspace.</p>
      <label className="field-label" htmlFor="operator-token">Operator token</label><input id="operator-token" type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} required />
      {loginError && <p role="alert" className="form-error">{loginError}</p>}
      <button className="btn btn-primary">Open workspace <ArrowRight size={16} aria-hidden /></button>
    </form></main>
  );

  const runningHere = running?.target === target ? running : null;
  const workflow = viewing === null ? selected?.workflow ?? null : messages.find((message) => message.draft_revision === viewing && message.workflow)?.workflow ?? null;
  const phone = viewport === "phone";
  const listStatic = viewport === "wide" || viewport === "medium";
  const openDetails = () => { if (viewport === "wide") setShowDetails(true); else setPane("details"); };
  const viewDraft = (revision: number) => { setViewing(revision); setFocus({ card: "decision", at: Date.now() }); openDetails(); };
  const cite = (evidence: string) => { setViewing(null); setFocus({ card: "evidence", evidence, at: Date.now() }); openDetails(); };
  const toggleInbox = () => { setInboxClosed(!inboxClosed); remember("hiver-inbox", inboxClosed ? "open" : "collapsed"); };
  // Without the details column, the orb sits above the message box instead of covering its button.
  const orbInCase = viewport !== "wide" || !showDetails;
  const railed = listStatic && inboxClosed;
  const list = <CaseList overview={overview} collapsed={railed} onCollapse={listStatic ? toggleInbox : undefined} cases={cases} loading={listLoading} query={query} onQuery={setQuery} onClear={() => setQuery(ALL)} onOpen={openCase} selected={selected?.case_id} hasMore={hasMore} onMore={() => loadList(cases.length).catch((cause) => setFailure({ error: asApiError(cause) }))} />;
  const details = selected ? <Inspector selected={selected} workflow={workflow} events={events} viewing={viewing} focus={focus} onFocus={setFocus} onViewCurrent={() => setViewing(null)} />
    : <div className="ins-card ins-empty"><Empty icon={<PanelRight size={20} />} title="Nothing open yet"><p>Open a case to see its decision, evidence and history.</p></Empty></div>;
  const guideHere = guide && (guide.caseId ?? NEW) === target ? guide : null;
  const runningStage = stages.find((stage) => stage.status === "running");

  const conversation = (
    <section className={`conversation ${orbInCase ? "has-orb" : ""}`} aria-label="Case">
      {selected ? <CaseHeader selected={selected} title={caseTitle({ ...selected, title: selected.workflow?.customer_goal })} turns={messages.filter((message) => message.kind === "CUSTOMER").length}
        lead={viewport === "tablet" && <button className="icon-btn" aria-label="Open case list" onClick={() => setPane("list")}><List size={18} /></button>}
        actions={<><button className="icon-btn" aria-label="Export case" title="Export case" onClick={exportCase}><Download size={18} /></button>
          {!phone && <button className="icon-btn" aria-label={viewport === "wide" && showDetails ? "Hide case details" : "Open case details"} title="Case details" onClick={() => viewport === "wide" ? setShowDetails(!showDetails) : setPane("details")}><PanelRight size={18} /></button>}</>} />
        : viewport === "tablet" && <header className="case-head"><button className="btn btn-small" onClick={() => setPane("list")}><List size={16} aria-hidden /> Case list</button></header>}
      <div className="conversation-scroll" ref={scroller} tabIndex={-1}>
        {!selected && !runningHere && (caseLoading ? <Skeleton rows={5} className="skeleton-thread" /> : failure && view.current !== NEW ? null : (
          <div className="welcome"><span className="brand-mark big"><OrbitMark size={28} /></span><h1>What did the customer say?</h1><p>Paste a message. The agent works out the issue, checks approved policy, and drafts a reply for you to review.</p>
            {canReview && !guideHere && <div className="examples">{EXAMPLES.map((example) => <button key={example.label} onClick={() => { setInput(example.text); textarea.current?.focus(); }}><strong>{example.label}</strong><span>{example.text}</span></button>)}</div>}</div>
        ))}
        {selected && <Conversation key={selected.case_id} selected={selected} messages={messages} canReview={canReview} busy={busy || !!runningHere} editing={editing} onEditing={setEditing} onView={viewDraft} onCite={cite}
          onApprove={() => change("approve", "POST", { expected_revision: selected.draft_revision }, `Draft ${selected.draft_revision} approved. It was not sent.`)}
          onReject={(reason) => change("reject", "POST", { expected_revision: selected.draft_revision, reason }, `Draft ${selected.draft_revision} rejected. The case is with a specialist.`)}
          onEscalate={() => change("escalate", "POST", undefined, "Escalated to a specialist.")}
          onResolve={() => change("resolve", "POST", undefined, "Case resolved.")}
          onSaveDraft={(text) => change("draft", "PATCH", { draft_response: text, expected_revision: selected.draft_revision }, `Saved as draft ${selected.draft_revision + 1}. It still needs approval.`)}
          onSpecialistReply={(text) => change("reply", "POST", { reply: text, expected_revision: selected.draft_revision, verified: true }, "Specialist reply saved. It was not sent.")} />}
        {runningHere && <ol className="thread thread-running" aria-label="In progress">
          <li className="row row-customer"><span className="avatar avatar-customer" aria-hidden><UserRound size={16} /></span><div className="row-body"><div className="row-name"><strong>Customer</strong><span className="tag">Not saved yet</span></div><div className="bubble">{runningHere.text}</div></div></li>
          <li className="row row-agent"><span className="avatar avatar-agent is-working" aria-hidden><OrbitMark size={18} /></span><div className="row-body"><div className="row-name" role="status"><strong>Agent is working{runningStage ? `: ${(STAGE_LABELS[runningStage.name] ?? pretty(runningStage.name)).toLowerCase()}` : ""}</strong></div><div className="draft-card"><LiveStages stages={stages} /></div></div></li>
        </ol>}
      </div>
      <div className="composer-area">
        {orbInCase && !copilot && <CopilotOrb id="open-copilot" onClick={() => setCopilot(true)} />}
        {guideHere && <GuideSteps guide={guideHere.guide} started={!!guideHere.caseId} selected={selected} messages={messages} events={events} onInsert={(text) => { setInput(text); textarea.current?.focus(); }} onClose={() => setGuide(null)} />}
        {failure && <FailureBanner failure={failure} note={input ? "Your text is still in the box below." : undefined} onDismiss={() => setFailure(null)} />}
        {canReview && selected?.status !== "FAILED" && (selected || view.current === NEW) && <div className="composer">
          <div className="composer-top"><label htmlFor="message-input">{selected ? "Simulated customer reply" : "Customer message"}</label><span className="tag">Test only</span></div>
          <textarea id="message-input" ref={textarea} rows={2} value={input} maxLength={5000} readOnly={!!runningHere} placeholder={selected ? "Type what the customer says next" : "Paste a customer message"} onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); send(); } }} />
          <div className="composer-bottom"><span>{input.length ? `${input.length} / 5000` : "Nothing is sent to a real customer"}</span><button className="btn btn-primary" disabled={!input.trim() || !!running || caseLoading} onClick={() => send()}>{runningHere ? <span className="spinner" aria-hidden /> : <Send size={15} aria-hidden />}{selected ? "Add customer reply" : "Analyze message"}</button></div>
        </div>}
      </div>
    </section>
  );

  return (
    <div className={`app ${collapsed ? "nav-collapsed" : ""}`}>
      <a className="skip-link" href="#main">Skip to content</a>
      <Sidebar view={page} onView={go} collapsed={collapsed} onCollapse={() => { setCollapsed(!collapsed); remember("hiver-sidebar", collapsed ? "open" : "collapsed"); }} open={menu} onClose={() => setMenu(false)} pending={overview?.status_counts.READY_FOR_REVIEW} identity={identity} />
      {menu && <div className="scrim" onClick={() => setMenu(false)} aria-hidden />}
      <div className="main-column">
        <TopBar diagnostics={diagnostics} theme={theme} onTheme={() => chooseTheme(theme === "midnight" ? "light" : "midnight")} onMenu={() => setMenu(true)} onNew={() => newCase()} onOpen={openCase} canReview={canReview} />
        <main id="main" tabIndex={-1} className={page === "workspace" ? "main-workspace" : "main-page"}>
          {page !== "workspace" && failure && <div className="page-failure"><FailureBanner failure={failure} onDismiss={() => setFailure(null)} /></div>}
          {page === "dashboard" && <Dashboard overview={overview} recent={attention} activity={activity} loading={homeLoading && !failure} onOpen={openCase} onGuide={newCase} canReview={canReview} onActivity={() => go("activity")} onList={(status: Status | "") => { setQuery({ ...ALL, status }); go("cases"); }} />}
          {page === "cases" && <CasesPage cases={cases} loading={listLoading && !failure} query={query} onQuery={setQuery} onClear={() => setQuery(ALL)} onOpen={openCase} hasMore={hasMore} onMore={() => loadList(cases.length).catch((cause) => setFailure({ error: asApiError(cause) }))} selected={selected?.case_id} />}
          {page === "activity" && <ActivityPage onOpen={openCase} />}
          {page === "evaluation" && <EvaluationPage />}
          {page === "settings" && <SettingsPage theme={theme} onTheme={chooseTheme} diagnostics={diagnostics} onCheck={refreshStatus} identity={identity} />}
          {page === "workspace" && <div className={`workspace workspace-${viewport} ${viewport === "wide" && !showDetails ? "no-details" : ""} ${railed ? "inbox-closed" : ""}`}>
            {phone && <div className="segmented workspace-switch" role="group" aria-label="Workspace view">{([["list", "Cases"], ["conversation", "Conversation"], ["details", "Details"]] as const).map(([id, label]) => <button key={id} aria-pressed={pane === id} onClick={() => setPane(id)}>{label}</button>)}</div>}
            {(listStatic || (phone && pane === "list")) && <section className="pane pane-list" aria-label="Case list">{list}</section>}
            {(!phone || pane === "conversation") && conversation}
            {((viewport === "wide" && showDetails) || (phone && pane === "details")) && <aside className="pane pane-details" aria-label="Case details">{details}</aside>}
            {viewport === "tablet" && pane === "list" && <Sheet side="left" label="Case list" onClose={() => setPane("conversation")}>{list}</Sheet>}
            {(viewport === "medium" || viewport === "tablet") && pane === "details" && <Sheet side="right" label="Case details" onClose={() => setPane("conversation")}>{details}</Sheet>}
          </div>}
        </main>
      </div>
      <Copilot open={copilot} onOpen={setCopilot} floating={!(page === "workspace" && orbInCase && (!phone || pane === "conversation"))} phone={phone} selected={selected} messages={messages} diagnostics={diagnostics} canReview={canReview} editingText={editing?.text ?? null}
        onUse={(text) => {
          if (!selected) return;
          setEditing({ mode: selected.status === "ESCALATED" ? "specialist" : "draft", text, revision: selected.draft_revision });
          setPage("workspace");
          setPane("conversation");
          if (phone) setCopilot(false);
          toast("Added to the editor. Nothing is saved yet.");
        }} />
      <Toasts items={toasts} onClose={(id) => setToasts((current) => current.filter((item) => item.id !== id))} />
    </div>
  );
}

function GuideSteps({ guide, started, selected, messages, events, onInsert, onClose }: { guide: Guide; started: boolean; selected: SupportCase | null; messages: Message[]; events: CaseEvent[]; onInsert: (text: string) => void; onClose: () => void }) {
  const steps = [{ text: "Send the example message.", done: started, insert: undefined as string | undefined }, ...guide.steps.map((step) => ({ text: step.text, insert: step.insert, done: !!selected && step.done(selected, messages, events) }))];
  const current = steps.findIndex((step) => !step.done);
  return (
    <section className="guide" aria-label="Guided example">
      <header><CirclePlay size={16} aria-hidden /><strong>{guide.title}</strong><span className="tag">Example</span><span className="grow" /><button className="icon-btn" aria-label="Close guide" onClick={onClose}><X size={15} /></button></header>
      <ol>{steps.map((step, index) => <li key={index} className={step.done ? "done" : index === current ? "current" : ""}><span className="step-mark" aria-hidden>{step.done ? <Check size={12} /> : index + 1}</span><span>{step.text}{step.done && <span className="sr-only"> Done.</span>}</span>{index === current && step.insert && <button className="btn btn-small" onClick={() => onInsert(step.insert!)}>Insert message</button>}</li>)}</ol>
      {current === -1 && <p role="status">Example finished.</p>}
    </section>
  );
}

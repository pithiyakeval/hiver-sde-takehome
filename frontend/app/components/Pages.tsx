"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity as ActivityIcon, ArrowRight, CheckCheck, CircleCheck, CircleX, Clock3, Database, FileText, Headset, Inbox, ListFilter, MessageCircle, MessageCirclePlus, Moon, Pencil, Play, RefreshCw, RotateCcw, Search, Server, Sun, TriangleAlert } from "lucide-react";
import { Activity, ago, API, api, ApiError, CaseSummary, caseTitle, clock, Diagnostics, EVENT_LABELS, Identity, INTENTS, Overview, pretty, Status, STATUS_LABELS, statusTone, time } from "../lib/support";
import { GUIDES, Guide } from "../lib/guides";
import { Empty, PriorityBadge, Skeleton, StatusBadge } from "./ui";

const EVENT_ICONS: Record<string, typeof Inbox> = { CASE_CREATED: MessageCirclePlus, CASE_APPROVED: CircleCheck, CASE_ESCALATED: Headset, CASE_RESOLVED: CheckCheck, DRAFT_EDITED: Pencil, CUSTOMER_TURN_ADDED: MessageCircle, CASE_REOPENED: RotateCcw, SPECIALIST_REPLY_RECORDED: Headset, DRAFT_REJECTED: CircleX, CASE_FAILED: TriangleAlert };

export function ActivityRows({ items, onOpen }: { items: Activity[]; onOpen: (id: string) => void }) {
  return (
    <ol className="activity">
      {items.map((item, index) => {
        const Icon = EVENT_ICONS[item.event_type] ?? ActivityIcon;
        return (
          <li key={`${item.case_id}-${item.created_at}-${index}`}><button onClick={() => onOpen(item.case_id)}>
            <span className="activity-icon" aria-hidden><Icon size={15} /></span>
            <span className="grow"><strong>{EVENT_LABELS[item.event_type] ?? pretty(item.event_type)}{item.draft_revision && ["CASE_APPROVED", "DRAFT_EDITED", "DRAFT_REJECTED"].includes(item.event_type) ? ` (draft ${item.draft_revision})` : ""}</strong><small>{item.title} · {item.case_id}</small></span>
            <span className="activity-meta">{item.actor}<time dateTime={item.created_at} title={clock(item.created_at)}>{ago(item.created_at)}</time></span>
          </button></li>
        );
      })}
    </ol>
  );
}

const TILES: { status: Status | ""; label: string; icon: typeof Inbox; hint: string }[] = [
  { status: "", label: "All cases", icon: Inbox, hint: "In this workspace" },
  { status: "READY_FOR_REVIEW", label: "Pending review", icon: Clock3, hint: "Waiting for a decision" },
  { status: "ESCALATED", label: "With a specialist", icon: Headset, hint: "Escalated and still open" },
  { status: "RESOLVED", label: "Resolved", icon: CheckCheck, hint: "Closed by a person" },
];

export function Dashboard({ overview, recent, activity, loading, onList, onOpen, onGuide, onActivity, canReview }: {
  overview: Overview | null; recent: CaseSummary[]; activity: Activity[]; loading: boolean; onList: (status: Status | "") => void; onOpen: (id: string) => void; onGuide: (guide: Guide) => void; onActivity: () => void; canReview: boolean;
}) {
  const rank = { high: 0, medium: 1, normal: 2 };
  const attention = recent.filter((item) => item.status === "READY_FOR_REVIEW" || item.status === "ESCALATED").sort((a, b) => rank[a.priority ?? "normal"] - rank[b.priority ?? "normal"]).slice(0, 6);
  const mix = (["READY_FOR_REVIEW", "ESCALATED", "AUTO_HANDLED", "RESOLVED", "FAILED"] as Status[]).map((status) => ({ status, count: overview?.status_counts[status] ?? 0 })).filter((item) => item.count);
  return (
    <div className="page">
      <header className="page-head"><div><h1>Dashboard</h1><p>What needs a person right now, from the cases saved in this workspace.</p></div></header>
      <section className="tiles" aria-label="Case counts">
        {TILES.map(({ status, label, icon: Icon, hint }) => (
          <button key={label} className="tile" onClick={() => onList(status)}>
            <span className={`tile-icon tone-${status ? statusTone(status) : "muted"}`} aria-hidden><Icon size={17} /></span>
            <span className="tile-label">{label}</span>
            {overview ? <strong>{status ? overview.status_counts[status] ?? 0 : overview.total_cases}</strong> : <span className="skeleton tile-skeleton" />}
            <small>{hint}</small>
          </button>
        ))}
      </section>
      {!!mix.length && overview && (
        <section className="card mix" aria-label="Cases by status">
          <div className="mix-bar" aria-hidden>{mix.map((item) => <span key={item.status} className={`fill-${statusTone(item.status)}`} style={{ flexGrow: item.count }} title={`${STATUS_LABELS[item.status]}: ${item.count}`} />)}</div>
          <ul>{mix.map((item) => <li key={item.status}><span className={`key fill-${statusTone(item.status)}`} aria-hidden />{STATUS_LABELS[item.status]} <strong>{item.count}</strong></li>)}
            {overview.escalation_rate != null && <li className="mix-extra">{Math.round(overview.escalation_rate * 100)}% routed to a specialist by the agent</li>}
            {overview.average_response_ms != null && <li>{time(overview.average_response_ms)} mean analysis time</li>}</ul>
        </section>
      )}
      <div className="dash-columns">
        <section className="card"><header className="card-head"><h2>Needs attention</h2><button className="link" onClick={() => onList("READY_FOR_REVIEW")}>View pending <ArrowRight size={14} aria-hidden /></button></header>
          {loading ? <Skeleton rows={4} /> : attention.length ? <ul className="compact-cases">{attention.map((item) => (
            <li key={item.case_id}><button onClick={() => onOpen(item.case_id)}><span className="grow"><strong>{caseTitle(item)}</strong><small>{item.customer_message}</small></span><PriorityBadge priority={item.priority} /><StatusBadge status={item.status} /></button></li>
          ))}</ul> : <Empty icon={<CheckCheck size={20} />} title="Nothing is waiting"><p>New cases that need a decision appear here.</p></Empty>}
        </section>
        <section className="card"><header className="card-head"><h2>Recent activity</h2><button className="link" onClick={onActivity}>View all <ArrowRight size={14} aria-hidden /></button></header>
          {loading ? <Skeleton rows={4} /> : activity.length ? <ActivityRows items={activity.slice(0, 6)} onOpen={onOpen} /> : <Empty icon={<ActivityIcon size={20} />} title="No activity yet"><p>Every decision is recorded here.</p></Empty>}
        </section>
      </div>
      {canReview && <section aria-labelledby="showcase-title" className="showcase">
        <header><h2 id="showcase-title">Guided examples</h2><p>Each one runs the real workflow on a fictional message and saves a case in this workspace.</p></header>
        <div>{GUIDES.map((guide) => (
          <article key={guide.id} className="card guide-card"><span className={`badge tone-${guide.tone}`}>{guide.tag}</span><h3>{guide.title}</h3><p>{guide.summary}</p>
            <button className="btn" onClick={() => onGuide(guide)}><Play size={14} aria-hidden /> Start example</button></article>
        ))}</div>
      </section>}
    </div>
  );
}

export type ListQuery = { q: string; status: Status | ""; intent: string; sort: "updated" | "created" };
export function ListControls({ query, onQuery, full }: { query: ListQuery; onQuery: (query: ListQuery) => void; full?: boolean }) {
  return (
    <div className="list-controls">
      <label className="field-search"><Search size={15} aria-hidden /><input type="search" aria-label="Filter this list" placeholder="Filter by text or case ID" value={query.q} maxLength={120} onChange={(event) => onQuery({ ...query, q: event.target.value })} /></label>
      <div className="selects">
        <select aria-label="Status" value={query.status} onChange={(event) => onQuery({ ...query, status: event.target.value as Status | "" })}>
          <option value="">All statuses</option>{(["READY_FOR_REVIEW", "ESCALATED", "AUTO_HANDLED", "RESOLVED"] as Status[]).map((status) => <option key={status} value={status}>{STATUS_LABELS[status]}</option>)}
        </select>
        {full && <select aria-label="Issue" value={query.intent} onChange={(event) => onQuery({ ...query, intent: event.target.value })}><option value="">All issues</option>{INTENTS.map((intent) => <option key={intent} value={intent}>{pretty(intent)}</option>)}</select>}
        <select aria-label="Sort" value={query.sort} onChange={(event) => onQuery({ ...query, sort: event.target.value as ListQuery["sort"] })}><option value="updated">Last updated</option><option value="created">Newest first</option></select>
      </div>
    </div>
  );
}
export function NoCases({ query, onClear }: { query: ListQuery; onClear: () => void }) {
  const filtered = query.q || query.status || query.intent;
  return <Empty icon={filtered ? <ListFilter size={20} /> : <Inbox size={20} />} title={filtered ? "No cases match" : "No cases yet"}>{filtered ? <button className="btn btn-small" onClick={onClear}>Clear filters</button> : <p>Select New case to add the first one.</p>}</Empty>;
}

export function CasesPage({ cases, loading, query, onQuery, onClear, onOpen, hasMore, onMore, selected }: {
  cases: CaseSummary[]; loading: boolean; query: ListQuery; onQuery: (query: ListQuery) => void; onClear: () => void; onOpen: (id: string) => void; hasMore: boolean; onMore: () => void; selected?: string;
}) {
  return (
    <div className="page">
      <header className="page-head"><div><h1>Cases</h1><p>Every conversation in this workspace, with the agent&apos;s latest decision.</p></div></header>
      <section className="card table-card">
        <ListControls query={query} onQuery={onQuery} full />
        {loading ? <Skeleton rows={6} /> : !cases.length ? <NoCases query={query} onClear={onClear} /> : (
          <table className="cases-table">
            <thead><tr><th scope="col">Case</th><th scope="col">Issue</th><th scope="col">Priority</th><th scope="col">Status</th><th scope="col">Updated</th></tr></thead>
            <tbody>{cases.map((item) => (
              <tr key={item.case_id} className={item.case_id === selected ? "is-selected" : ""} onClick={() => onOpen(item.case_id)}>
                <td><button onClick={(event) => { event.stopPropagation(); onOpen(item.case_id); }}><strong>{caseTitle(item)}</strong><small>{item.customer_message}</small></button><span className="case-id">{item.case_id}</span></td>
                <td data-label="Issue">{pretty(item.intent)}</td><td data-label="Priority"><PriorityBadge priority={item.priority} /></td><td data-label="Status"><StatusBadge status={item.status} /></td>
                <td data-label="Updated">{item.updated_at && <time dateTime={item.updated_at} title={clock(item.updated_at)}>{ago(item.updated_at)}</time>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
        {hasMore && !loading && <button className="btn load-more" onClick={onMore}>Load more</button>}
      </section>
    </div>
  );
}

export function ActivityPage({ onOpen }: { onOpen: (id: string) => void }) {
  const [items, setItems] = useState<Activity[] | null>(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(async (offset: number) => {
    try {
      const page = await api<Activity[]>(`${API}/activity?limit=50&offset=${offset}`);
      setItems((current) => offset ? [...(current ?? []), ...page] : page);
      setMore(page.length === 50);
      setError("");
    } catch (cause) { setError((cause as ApiError).message); }
  }, []);
  useEffect(() => { load(0); }, [load]);
  return (
    <div className="page page-narrow">
      <header className="page-head"><div><h1>Activity</h1><p>The audit trail for this workspace, newest first.</p></div><button className="btn" onClick={() => load(0)}><RefreshCw size={15} aria-hidden /> Refresh</button></header>
      <section className="card">
        {error ? <Empty icon={<TriangleAlert size={20} />} title="Couldn't load activity"><p role="alert">{error}</p><button className="btn btn-small" onClick={() => load(0)}>Try again</button></Empty>
          : !items ? <Skeleton rows={7} /> : items.length ? <ActivityRows items={items} onOpen={onOpen} /> : <Empty icon={<ActivityIcon size={20} />} title="No activity yet"><p>Create a case to start the trail.</p></Empty>}
        {more && !error && <button className="btn load-more" onClick={() => load(items?.length ?? 0)}>Load more</button>}
      </section>
    </div>
  );
}

const CHECKS = [{ key: "database", label: "Database", detail: "Cases, conversations and audit history", icon: Database }, { key: "retrieval_corpus", label: "Past conversations", detail: "Used for wording only", icon: FileText }, { key: "model", label: "Language model", detail: "", icon: Server }] as const;
const HEALTH: Record<string, { text: string; tone: string }> = { ok: { text: "Working", tone: "success" }, synthetic: { text: "Not used in demo mode", tone: "teal" }, missing: { text: "Not installed", tone: "warning" }, needs_migration: { text: "Needs migration", tone: "warning" } };
export function SettingsPage({ theme, onTheme, diagnostics, onCheck, identity }: { theme: string; onTheme: (theme: string) => void; diagnostics: Diagnostics | null; onCheck: () => void; identity: Identity }) {
  return (
    <div className="page page-narrow">
      <header className="page-head"><div><h1>Settings</h1><p>Appearance is saved in this browser.</p></div></header>
      <section className="card setting"><h2>Appearance</h2>
        <div className="theme-options" role="radiogroup" aria-label="Theme">{[["light", "Light", Sun], ["midnight", "Midnight", Moon]].map(([id, label, Icon]) => {
          const ThemeIcon = Icon as typeof Sun;
          return <label key={id as string} className={theme === id ? "is-active" : ""}><input type="radio" name="theme" value={id as string} checked={theme === id} onChange={() => onTheme(id as string)} /><ThemeIcon size={18} aria-hidden />{label as string}</label>;
        })}</div>
      </section>
      <section className="card setting"><header className="card-head"><h2>System health</h2><button className="btn btn-small" onClick={onCheck}><RefreshCw size={14} aria-hidden /> Check again</button></header>
        <ul className="health">{CHECKS.map(({ key, label, detail, icon: Icon }) => {
          const health = diagnostics ? HEALTH[diagnostics[key]] ?? { text: "Unavailable", tone: "danger" } : { text: "Checking", tone: "muted" };
          return <li key={key}><Icon size={18} aria-hidden /><span className="grow"><strong>{label}</strong><small>{key === "model" ? diagnostics?.model_name : detail}</small></span><span className={`badge tone-${health.tone}`}><span className="badge-dot" aria-hidden />{health.text}</span></li>;
        })}</ul>
        {diagnostics?.database === "needs_migration" && <p className="note">The database is behind this version. Run <code>python -m alembic upgrade head</code>.</p>}
      </section>
      <section className="card setting"><h2>Signed in as</h2><dl className="facts"><div><dt>Operator</dt><dd>{identity.id}</dd></div><div><dt>Workspace</dt><dd>{identity.workspace_id}</dd></div><div><dt>Role</dt><dd>{pretty(identity.role)}</dd></div></dl></section>
    </div>
  );
}

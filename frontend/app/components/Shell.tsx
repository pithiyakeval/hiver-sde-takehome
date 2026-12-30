"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Activity, FlaskConical, Inbox, LayoutDashboard, Menu, MessagesSquare, Moon, PanelLeftClose, PanelLeftOpen, Plus, Search, Settings, Sun, X } from "lucide-react";
import { API, api, ApiError, CaseSummary, caseTitle, Diagnostics, Identity } from "../lib/support";
import { StatusBadge } from "./ui";

export const VERSION = "Hiver Studio V4";
export const BUILD = process.env.NEXT_PUBLIC_BUILD ?? "dev";
export type View = "dashboard" | "cases" | "workspace" | "activity" | "evaluation" | "settings";
const NAV: { view: View; label: string; icon: typeof Inbox }[] = [
  { view: "dashboard", label: "Dashboard", icon: LayoutDashboard }, { view: "cases", label: "Cases", icon: Inbox },
  { view: "workspace", label: "Agent workspace", icon: MessagesSquare }, { view: "activity", label: "Activity", icon: Activity },
  { view: "evaluation", label: "Evaluation", icon: FlaskConical }, { view: "settings", label: "Settings", icon: Settings },
];

export function OrbitMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden className="orbit-mark">
      <circle cx="12" cy="12" r="3.6" fill="currentColor" />
      <g className="orbit-ring"><ellipse cx="12" cy="12" rx="10" ry="4.6" transform="rotate(-32 12 12)" stroke="currentColor" strokeWidth="1.7" opacity=".85" /><circle cx="20.3" cy="6.6" r="1.9" fill="currentColor" /></g>
    </svg>
  );
}

export function Sidebar({ view, onView, collapsed, onCollapse, open, onClose, pending, identity }: {
  view: View; onView: (view: View) => void; collapsed: boolean; onCollapse: () => void; open: boolean; onClose: () => void; pending: number | undefined; identity: Identity;
}) {
  const active = NAV.findIndex((item) => item.view === view);
  return (
    <aside className={`sidebar ${collapsed ? "is-collapsed" : ""} ${open ? "is-open" : ""}`} aria-label="Main">
      <div className="brand"><span className="brand-mark"><OrbitMark size={21} /></span><span className="side-text">Hiver Studio<small>AI support operations</small></span>
        <button className="icon-btn only-phone" aria-label="Close menu" onClick={onClose}><X size={18} /></button></div>
      <nav>
        <span className="nav-indicator" style={{ transform: `translateY(${active * 44}px)` }} aria-hidden />
        {NAV.map(({ view: id, label, icon: Icon }) => (
          <button key={id} className="nav-item" aria-current={view === id ? "page" : undefined} title={collapsed ? label : undefined} onClick={() => onView(id)}>
            <Icon size={18} aria-hidden /><span className="side-text">{label}</span>
            {id === "cases" && !!pending && <span className="nav-count" aria-label={`${pending} pending review`}>{pending}</span>}
          </button>
        ))}
      </nav>
      <div className="sidebar-foot">
        <p className="version side-text" data-testid="sidebar-version">{VERSION}<small>Build {BUILD}</small></p>
        <button className="nav-item only-desktop" onClick={onCollapse} aria-expanded={!collapsed}>{collapsed ? <PanelLeftOpen size={18} aria-hidden /> : <PanelLeftClose size={18} aria-hidden />}<span className="side-text">{collapsed ? "Expand sidebar" : "Collapse sidebar"}</span></button>
        <div className="who"><span className="avatar avatar-you" aria-hidden>{identity.id.slice(0, 1).toUpperCase()}</span><span className="side-text">{identity.id}<small>{identity.workspace_id} · {identity.role}</small></span></div>
      </div>
    </aside>
  );
}

export function connection(diagnostics: Diagnostics | null) {
  if (!diagnostics) return { tone: "muted", label: "Checking connection", model: "Checking model" };
  if (diagnostics.database !== "ok") return { tone: "danger", label: diagnostics.database === "needs_migration" ? "Database needs migration" : "Service offline", model: "Unavailable" };
  if (diagnostics.mode === "synthetic_demo") return { tone: "teal", label: "Demo mode, no language model", model: "Demo mode: replies come from approved policy" };
  if (diagnostics.model === "ok") return { tone: "success", label: `Connected to ${diagnostics.model_name}`, model: `Model: ${diagnostics.model_name}` };
  return { tone: "warning", label: "Language model unavailable", model: "Model unavailable: policy replies only" };
}

export function TopBar({ diagnostics, theme, onTheme, onMenu, onNew, onOpen, canReview }: {
  diagnostics: Diagnostics | null; theme: string; onTheme: () => void; onMenu: () => void; onNew: () => void; onOpen: (id: string) => void; canReview: boolean;
}) {
  const status = connection(diagnostics);
  return (
    <header className="topbar">
      <button className="icon-btn only-phone" aria-label="Open menu" onClick={onMenu}><Menu size={20} /></button>
      <span className="version-pill" data-testid="version" title={`${VERSION}, build ${BUILD}`}><b>{VERSION}</b><span>build {BUILD}</span></span>
      <GlobalSearch onOpen={onOpen} />
      <span className={`connection tone-${status.tone}`} title={status.label}><span className="badge-dot" aria-hidden /><span className="connection-text">{status.label}</span></span>
      <button className="icon-btn" aria-label={theme === "midnight" ? "Switch to light theme" : "Switch to midnight theme"} onClick={onTheme}>{theme === "midnight" ? <Sun size={18} /> : <Moon size={18} />}</button>
      {canReview && <button className="btn btn-primary new-case" onClick={onNew}><Plus size={16} aria-hidden /><span>New case</span></button>}
    </header>
  );
}

function GlobalSearch({ onOpen }: { onOpen: (id: string) => void }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [result, setResult] = useState<{ query: string; items: CaseSummary[]; error?: string } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useId();
  const query = text.trim();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); input.current?.focus(); input.current?.select(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (query.length < 2) { setResult(null); return; }
    const abort = new AbortController();
    const timer = window.setTimeout(() => {
      api<CaseSummary[]>(`${API}/cases?limit=8&sort=updated&q=${encodeURIComponent(query)}`, { signal: abort.signal })
        .then((items) => { setResult({ query, items }); setActive(0); })
        .catch((cause) => { if (!abort.signal.aborted) setResult({ query, items: [], error: (cause as ApiError).message }); });
    }, 200);
    return () => { window.clearTimeout(timer); abort.abort(); };
  }, [query]);
  const items = result?.items ?? [];
  const show = open && query.length >= 2;
  function choose(id: string) { setText(""); setOpen(false); input.current?.blur(); onOpen(id); }
  return (
    <div className="global-search" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}>
      <Search size={16} aria-hidden />
      <input ref={input} type="search" role="combobox" aria-label="Search all cases" aria-expanded={show} aria-controls={list} aria-activedescendant={show && items[active] ? `${list}-${active}` : undefined} aria-autocomplete="list"
        placeholder="Search all cases" value={text} maxLength={120} onFocus={() => setOpen(true)} onChange={(event) => { setText(event.target.value); setOpen(true); }}
        onKeyDown={(event) => {
          if (event.key === "Escape") { setOpen(false); setText(""); }
          else if (event.key === "ArrowDown" && items.length) { event.preventDefault(); setActive((active + 1) % items.length); }
          else if (event.key === "ArrowUp" && items.length) { event.preventDefault(); setActive((active - 1 + items.length) % items.length); }
          else if (event.key === "Enter" && items[active] && result?.query === query) choose(items[active].case_id);
        }} />
      <kbd aria-hidden>Ctrl K</kbd>
      {show && (
        <div className="search-results">
          <ul id={list} role="listbox" aria-label="Matching cases">
            {items.map((item, index) => (
              <li key={item.case_id} id={`${list}-${index}`} role="option" aria-selected={index === active} onMouseEnter={() => setActive(index)} onMouseDown={(event) => { event.preventDefault(); choose(item.case_id); }}>
                <span><strong>{caseTitle(item)}</strong><small>{item.case_id} · {item.customer_message}</small></span><StatusBadge status={item.status} />
              </li>
            ))}
          </ul>
          {!items.length && <p role="status">{result?.error ?? (result?.query === query ? `No cases match “${query}”.` : "Searching…")}</p>}
        </div>
      )}
    </div>
  );
}

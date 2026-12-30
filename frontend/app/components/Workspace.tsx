"use client";

import { ReactNode } from "react";
import { PanelLeftClose, PanelLeftOpen, Search, X } from "lucide-react";
import { ago, CaseSummary, caseTitle, clock, Overview, pretty, Status, STATUS_LABELS } from "../lib/support";
import { IntentIcon } from "./CaseHeader";
import { ListQuery, NoCases } from "./Pages";
import { PriorityBadge, Skeleton, StatusBadge, useModal } from "./ui";

const FILTERS: [Status | "", string][] = [["", "All"], ["READY_FOR_REVIEW", "Pending"], ["ESCALATED", "Specialist"], ["RESOLVED", "Resolved"]];

export function CaseList({ cases, loading, query, onQuery, onClear, onOpen, selected, hasMore, onMore, overview, collapsed, onCollapse }: {
  cases: CaseSummary[]; loading: boolean; query: ListQuery; onQuery: (query: ListQuery) => void; onClear: () => void; onOpen: (id: string) => void; selected?: string; hasMore: boolean; onMore: () => void; overview: Overview | null; collapsed?: boolean; onCollapse?: () => void;
}) {
  if (collapsed) return (
    <div className="inbox-rail">
      <button className="icon-btn" aria-label="Expand inbox" title="Expand inbox" onClick={onCollapse}><PanelLeftOpen size={18} /></button>
      <ul>{cases.map((item) => <li key={item.case_id}><button className={`rail-case status-${item.status.toLowerCase()}`} aria-current={item.case_id === selected || undefined} aria-label={`${caseTitle(item)}, ${STATUS_LABELS[item.status]}, ${item.case_id}`} title={`${caseTitle(item)} · ${STATUS_LABELS[item.status]}`} onClick={() => onOpen(item.case_id)}><IntentIcon intent={item.intent} /><i aria-hidden /></button></li>)}</ul>
    </div>
  );
  return (
    <>
      <div className="inbox-head"><h2>Inbox</h2><select aria-label="Sort" value={query.sort} onChange={(event) => onQuery({ ...query, sort: event.target.value as ListQuery["sort"] })}><option value="updated">Last updated</option><option value="created">Newest first</option></select>{onCollapse && <button className="icon-btn" aria-label="Collapse inbox" title="Collapse inbox" onClick={onCollapse}><PanelLeftClose size={18} /></button>}</div>
      <div className="inbox-tools">
        <label className="field-search"><Search size={15} aria-hidden /><input type="search" aria-label="Filter this list" placeholder="Search text or case ID" value={query.q} maxLength={120} onChange={(event) => onQuery({ ...query, q: event.target.value })} /></label>
        <div className="filter-chips" role="group" aria-label="Status">{FILTERS.map(([status, label]) => <button key={label} aria-pressed={query.status === status} onClick={() => onQuery({ ...query, status })}>{label}{overview && <b>{status ? overview.status_counts[status] ?? 0 : overview.total_cases}</b>}</button>)}</div>
      </div>
      <div className="case-list-scroll">
        {loading ? <Skeleton rows={6} className="skeleton-cards" /> : cases.length ? <ul className="case-list">{cases.map((item) => (
          <li key={item.case_id}><button className={`status-${item.status.toLowerCase()}`} aria-current={item.case_id === selected || undefined} onClick={() => onOpen(item.case_id)}>
            <span className="case-icon"><IntentIcon intent={item.intent} /></span>
            <span className="case-main">
              <span className="case-top"><strong>{caseTitle(item)}</strong>{item.updated_at && <time dateTime={item.updated_at} title={clock(item.updated_at)}>{ago(item.updated_at)}</time>}</span>
              <span className="case-text">{item.customer_message}</span>
              <span className="case-foot"><StatusBadge status={item.status} />{item.priority !== "normal" && <PriorityBadge priority={item.priority} />}</span>
              <span className="case-sub">{item.case_id} · {pretty(item.intent)}</span>
            </span>
          </button></li>
        ))}</ul> : <NoCases query={query} onClear={onClear} />}
        {hasMore && !loading && <button className="btn load-more" onClick={onMore}>Load more</button>}
      </div>
    </>
  );
}

/** A side panel over the page. */
export function Sheet({ side, label, onClose, children }: { side: "left" | "right"; label: string; onClose: () => void; children: ReactNode }) {
  const ref = useModal();
  return (
    <dialog ref={ref} className={`sheet sheet-${side}`} aria-label={label} onCancel={(event) => { event.preventDefault(); onClose(); }} onClick={(event) => { if (event.target === ref.current) onClose(); }}>
      <div className="sheet-inner"><button className="icon-btn sheet-close" aria-label={`Close ${label.toLowerCase()}`} onClick={onClose}><X size={18} /></button>{children}</div>
    </dialog>
  );
}

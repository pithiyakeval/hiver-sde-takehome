"use client";

import { ReactNode, useEffect, useRef, useState } from "react";
import { Check, CircleAlert, CircleCheck, Copy, Flame, RotateCcw, X } from "lucide-react";
import { ApiError, Priority, Status, STATUS_LABELS, statusTone } from "../lib/support";

export function StatusBadge({ status }: { status: Status }) {
  return <span className={`badge tone-${statusTone(status)}`}><span className="badge-dot" aria-hidden />{STATUS_LABELS[status]}</span>;
}
export function PriorityBadge({ priority }: { priority?: Priority }) {
  if (!priority) return null;
  return <span className={`priority priority-${priority}`} title="Set from the risk level and the customer's tone">{priority === "high" && <Flame size={12} aria-hidden />}{priority === "high" ? "High" : priority === "medium" ? "Medium" : "Normal"}<span className="sr-only"> priority</span></span>;
}
export function Skeleton({ rows = 4, className = "" }: { rows?: number; className?: string }) {
  return <div className={`skeletons ${className}`} role="status"><span className="sr-only">Loading</span>{Array.from({ length: rows }, (_, index) => <span key={index} className="skeleton" aria-hidden />)}</div>;
}
export function Empty({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return <div className="empty"><span className="empty-icon" aria-hidden>{icon}</span><strong>{title}</strong>{children}</div>;
}
export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  return (
    <button type="button" className="btn btn-quiet btn-small" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setState("done"); } catch { setState("failed"); }
      window.setTimeout(() => setState("idle"), 1800);
    }}>{state === "done" ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}<span aria-live="polite">{state === "done" ? "Copied" : state === "failed" ? "Couldn't copy" : label}</span></button>
  );
}

export type Failure = { error: ApiError; retry?: () => void; reload?: () => void };
export function FailureBanner({ failure, note, onDismiss }: { failure: Failure; note?: string; onDismiss: () => void }) {
  return (
    <div className="failure" role="alert">
      <CircleAlert size={18} aria-hidden />
      <div><strong>{failure.error.message}</strong>
        {(note || failure.error.reference) && <small>{note}{note && " "}{failure.error.reference && <>Reference: <code>{failure.error.reference}</code></>}</small>}</div>
      {failure.reload && <button className="btn btn-small" onClick={failure.reload}><RotateCcw size={14} aria-hidden /> Reload case</button>}
      {failure.retry && <button className="btn btn-small" onClick={failure.retry}><RotateCcw size={14} aria-hidden /> Try again</button>}
      <button className="icon-btn" aria-label="Dismiss error" onClick={onDismiss}><X size={16} /></button>
    </div>
  );
}

export function Toasts({ items, onClose }: { items: { id: number; text: string }[]; onClose: (id: number) => void }) {
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((item) => <div className="toast" key={item.id}><CircleCheck size={17} aria-hidden /><span>{item.text}</span><button className="icon-btn" aria-label="Dismiss message" onClick={() => onClose(item.id)}><X size={14} /></button></div>)}
    </div>
  );
}

/** Opens a native modal dialog, which keeps focus inside, and gives focus back to whatever opened it. */
export function useModal() {
  const ref = useRef<HTMLDialogElement>(null);
  // Read while rendering: an autofocused field inside the dialog takes focus before effects run.
  const [opener] = useState(() => typeof document === "undefined" ? null : document.activeElement as HTMLElement | null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => { dialog?.close(); opener?.focus(); };
  }, [opener]);
  return ref;
}


export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useModal();
  return (
    <dialog ref={ref} className={`dialog ${wide ? "dialog-wide" : ""}`} aria-labelledby="dialog-title" onCancel={(event) => { event.preventDefault(); onClose(); }} onClick={(event) => { if (event.target === ref.current) onClose(); }}>
      <div className="dialog-inner">
        <header><h2 id="dialog-title">{title}</h2><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={18} /></button></header>
        {children}
      </div>
    </dialog>
  );
}

export type Viewport = "wide" | "medium" | "tablet" | "phone";
/** wide: three panes. medium: details become a sheet. tablet and phone: the case list does too. */
export function useViewport(): Viewport {
  const [viewport, setViewport] = useState<Viewport>("wide");
  useEffect(() => {
    const read = () => setViewport(window.innerWidth >= 1280 ? "wide" : window.innerWidth >= 960 ? "medium" : window.innerWidth >= 700 ? "tablet" : "phone");
    read();
    window.addEventListener("resize", read);
    return () => window.removeEventListener("resize", read);
  }, []);
  return viewport;
}

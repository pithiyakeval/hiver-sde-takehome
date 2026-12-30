"use client";

import { ReactNode } from "react";
import { CreditCard, Crown, KeyRound, MessageCircleQuestion, Package, PackageOpen, PackageX, Truck, Undo2, Wrench } from "lucide-react";
import { ago, clock, pretty, STATUS_LABELS, SupportCase, time } from "../lib/support";
import { CopyButton } from "./ui";

const ICONS: Record<string, typeof Package> = {
  account_or_access: KeyRound, order_status: Package, delivery_late: Truck, delivery_promise: Truck, delivered_not_received: PackageX, missing_or_wrong_item: PackageX,
  damaged_item_or_package: PackageOpen, return_or_refund: Undo2, payment_or_charge: CreditCard, prime_membership: Crown, product_or_device_help: Wrench,
};
export function IntentIcon({ intent, size = 18 }: { intent: string; size?: number }) {
  const Icon = ICONS[intent] ?? MessageCircleQuestion;
  return <Icon size={size} aria-hidden />;
}
export function RiskMeter({ level }: { level: "low" | "medium" | "high" }) {
  const filled = { low: 1, medium: 2, high: 3 }[level];
  return <span className={`risk-meter risk-is-${level}`}><span className="risk-bars" aria-hidden>{[1, 2, 3].map((step) => <i key={step} className={step <= filled ? "on" : ""} />)}</span>{pretty(level)}<span className="sr-only"> risk</span></span>;
}

export function CaseHeader({ selected, title, turns, lead, actions }: { selected: SupportCase; title: string; turns: number; lead?: ReactNode; actions: ReactNode }) {
  return (
    <header className="case-hero" aria-label="Case summary">
      <div className="hero-top">
        {lead}
        <span className="hero-icon"><IntentIcon intent={selected.intent} size={22} /></span>
        <div className="grow"><p className="hero-id"><span data-testid="case-id">{selected.case_id}</span><CopyButton text={selected.case_id} label="Copy ID" /></p><h1>{title}</h1></div>
        <div className="hero-actions">{actions}</div>
      </div>
      <dl className="hero-facts">
        <div><dt>Issue</dt><dd>{pretty(selected.intent)}</dd></div>
        <div><dt>Risk</dt><dd>{selected.workflow ? <RiskMeter level={selected.workflow.risk_level} /> : "Not recorded"}</dd></div>
        <div><dt>Status</dt><dd><span className={`hero-status status-${selected.status.toLowerCase()}`}><i aria-hidden />{STATUS_LABELS[selected.status]}</span></dd></div>
        <div><dt>Updated</dt><dd title={selected.updated_at && clock(selected.updated_at)}>{selected.updated_at ? ago(selected.updated_at) : "Not recorded"}</dd></div>
        <div><dt>Analysis time</dt><dd>{time(selected.performance.total_ms)}</dd></div>
        <div><dt>Draft</dt><dd data-testid="draft-version">Version {selected.draft_revision}{turns > 1 && <small> · {turns} messages</small>}</dd></div>
      </dl>
    </header>
  );
}

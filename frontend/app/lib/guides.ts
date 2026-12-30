import { CaseEvent, Message, SupportCase } from "./support";

/** Guided examples use fictional messages and the normal workflow. Progress is read from the saved case. */
export type Guide = { id: string; tag: string; tone: string; title: string; summary: string; first: string; steps: { text: string; insert?: string; done: (item: SupportCase, messages: Message[], events: CaseEvent[]) => boolean }[] };
const customers = (messages: Message[]) => messages.filter((message) => message.kind === "CUSTOMER").length;
const has = (events: CaseEvent[], type: string) => events.some((event) => event.event_type === type);

export const GUIDES: Guide[] = [
  { id: "simple", tag: "Straightforward", tone: "indigo", title: "Approve a simple reply", summary: "An order question that approved policy can answer. You check the draft and approve it.",
    first: "Where can I see the latest status of my fictional order?",
    steps: [{ text: "Read the draft, then approve it.", done: (_, __, events) => has(events, "CASE_APPROVED") }, { text: "Mark the case resolved.", done: (item) => item.status === "RESOLVED" }] },
  { id: "follow-up", tag: "Follow-up", tone: "violet", title: "Handle a customer reply", summary: "A damaged item, then a request for a replacement. The agent updates its decision.",
    first: "My lamp arrived broken.",
    steps: [{ text: "Add the customer's reply.", insert: "The shade is cracked. I want a replacement.", done: (_, messages) => customers(messages) > 1 }, { text: "See why the decision changed, then write a specialist reply.", done: (_, __, events) => has(events, "SPECIALIST_REPLY_RECORDED") }] },
  { id: "high-risk", tag: "High risk", tone: "warning", title: "Review an escalation", summary: "A duplicate charge. The agent won't promise a refund and hands the case to a person.",
    first: "I was charged twice for the same order.",
    steps: [{ text: "Add the customer's reply.", insert: "Both charges show as completed.", done: (_, messages) => customers(messages) > 1 }, { text: "Check the evidence, write a specialist reply, then resolve the case.", done: (item) => item.status === "RESOLVED" }] },
];

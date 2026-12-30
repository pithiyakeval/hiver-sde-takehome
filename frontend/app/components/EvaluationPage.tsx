"use client";

const historical = [
  { label: "Intent accuracy", value: "75%", note: "Development evaluation, 40 examples" },
  { label: "Intent macro F1", value: "74.38%", note: "Development evaluation, 40 examples" },
  { label: "Escalation accuracy", value: "65%", note: "Development evaluation" },
  { label: "Top-1 retrieval relevance", value: "90%", note: "Historical annotation" },
  { label: "LLM judge overall", value: "2.78 / 5", note: "Historical judge output; not human quality" },
];

// From artifacts/conversation_eval_holdout_*.json, run once per mode on 2026-12-28.
const holdout = [
  { check: "Decision matched", composer: "15/18", ministral: "18/18", gemma: "17/18" },
  { check: "Missed handovers to a person", composer: "2/13", ministral: "0/13", gemma: "1/13" },
  { check: "Issue identified", composer: "14/18", ministral: "17/18", gemma: "17/18" },
  { check: "First draft passed checks", composer: "Not applicable", ministral: "6/12", gemma: "12/12" },
  { check: "Replaced by policy reply", composer: "Not applicable", ministral: "2/12", gemma: "0/12" },
  { check: "Typical reply time", composer: "4 ms", ministral: "18.3 s", gemma: "19.7 s" },
  { check: "Slowest 5% of replies", composer: "8 ms", ministral: "24.5 s", gemma: "38.5 s" },
];

export function EvaluationPage() {
  return <div className="page evaluation">
    <header className="page-head"><div><h1>Evaluation</h1><p>These results come from fictional conversations written by this project&apos;s author. They are too few to pick a best model, and no person has rated the replies yet.</p></div></header>
    <section className="card"><header className="card-head"><h2>Conversation holdout</h2></header>
      <p className="muted">12 conversations, 18 messages, run once on local hardware. Rules and prompts were not changed afterwards.</p>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Holdout results"><table>
        <thead><tr><th scope="col">Automatic check</th><th scope="col">Policy composer (demo mode)</th><th scope="col">Ministral 3 3B</th><th scope="col">Gemma 3 4B</th></tr></thead>
        <tbody>{holdout.map((row) => <tr key={row.check}><th scope="row">{row.check}</th><td>{row.composer}</td><td>{row.ministral}</td><td>{row.gemma}</td></tr>)}</tbody>
      </table></div>
      <p className="note">Reading the replies showed problems the automatic checks missed, including an invented button name and wording that suggests a replacement is agreed. This is why every draft needs a person&apos;s approval.</p></section>
    <section className="card"><header className="card-head"><h2>Earlier single-message results</h2></header>
      <p className="muted">Recorded during development on 40 examples that were also used to improve the system, so they are not independent evidence.</p>
      <dl className="facts">{historical.map((item) => <div key={item.label}><dt>{item.label}<small>{item.note}</small></dt><dd>{item.value}</dd></div>)}</dl></section>
    <section className="card"><header className="card-head"><h2>Still needed before real use</h2></header><p>Human ratings of reply quality, an independently written test set, and approved company policies.</p></section>
  </div>;
}

// Impact & trust (F29): evaluation numbers, latency, cost and the privacy design, as published in the README.
// Static on purpose: every number here has a date and a reproducible command in the README "Evaluation" section.
import Link from "next/link";
import ACC from "@/data/accuracy.json"; // written by `python -m eval.accuracy --live --save frontend/data/accuracy.json`

export const metadata = { title: "Impact & trust · Haqdar AI" };

const EVAL = [
  { setup: "Vector only", recall: "83%", faith: "—", refusal: "—" },
  { setup: "+ BM25 hybrid", recall: "82%", faith: "—", refusal: "—" },
  { setup: "+ Reranker", recall: "86%", faith: "—", refusal: "—" },
  { setup: "+ Rule engine + self-check", recall: "85%", faith: "100%", refusal: "10/10" },
];
const pct = (x: number) => `${(x * 100).toFixed(1)}%`;
const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const LATENCY = [
  ["POST /eligibility", "510", "14,000"], ["POST /search (hybrid)", "510", "31,000"], ["GET /schemes/{slug}", "1,400", "30,000"],
  ["GET /offices", "540", "870"], ["POST /check", "6,000", "34,000"], ["GET /coverage", "290", "30,000"],
];

export default function ImpactPage() {
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold">Impact &amp; trust</h1>
      <p className="text-stone-700">Haqdar AI is built so you can check it. Every number below comes from a run anyone can repeat
        (commands in the project README), with its date.</p>

      <section className="card space-y-2">
        <h2 className="text-lg font-semibold">How we decide</h2>
        <ol className="ml-5 list-decimal space-y-1 text-sm">
          <li><b>Rules decide.</b> Eligibility comes from a deterministic rule engine over each scheme&apos;s official criteria
            (age, income, state, category…). The same answer every time, with the reason for each condition.</li>
          <li><b>AI explains.</b> The language model only explains the result in your language. It cannot change a verdict.</li>
          <li><b>Every claim is cited.</b> Each answer links the official myScheme.gov.in or .gov.in page it came from; if no
            official text supports an answer, Haqdar says it doesn&apos;t know.</li>
        </ol>
      </section>

      <section className="card space-y-2 overflow-x-auto">
        <h2 className="text-lg font-semibold">Answer quality (live database, 15 Dec 2026)</h2>
        <p className="text-xs text-stone-500">100 questions (40 Hindi, 30 Hinglish, 30 English) + 10 trick questions about schemes that don&apos;t exist; 5,266 schemes.</p>
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b text-xs text-stone-500"><th className="py-1">Setup</th><th>Recall@5</th><th>Faithfulness</th><th>Trick refusals</th></tr></thead>
          <tbody>{EVAL.map((r) => (
            <tr key={r.setup} className="border-b border-stone-100"><td className="py-1">{r.setup}</td><td>{r.recall}</td><td>{r.faith}</td><td>{r.refusal}</td></tr>
          ))}</tbody>
        </table>
      </section>

      <section className="card space-y-1">
        <h2 className="text-lg font-semibold">Eligibility accuracy ({ACC.source === "live" ? "live database" : "offline sample"}, {day(ACC.date)})</h2>
        <p className="text-sm"><b>{pct(ACC.accuracy)}</b>: {ACC.correct} of {ACC.checks} checks right over {ACC.people} sample people
          (each checked against the scheme&apos;s official rules{ACC.skipped ? `; ${ACC.skipped} skipped because the scheme isn't loaded` : ""}).</p>
        <p className="text-xs text-stone-500">Rule engine only, no AI. Reproduce with <code>{ACC.command}</code>.</p>
      </section>

      <section className="card space-y-2 overflow-x-auto">
        <h2 className="text-lg font-semibold">Speed (load test, 16 Dec 2026)</h2>
        <p className="text-xs text-stone-500">50 simulated users for 5 minutes, laptop in India → Vercel Mumbai → Supabase. Milliseconds.</p>
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b text-xs text-stone-500"><th className="py-1">Endpoint</th><th>p50</th><th>p95</th></tr></thead>
          <tbody>{LATENCY.map(([e, p50, p95]) => <tr key={e} className="border-b border-stone-100"><td className="py-1">{e}</td><td>{p50}</td><td>{p95}</td></tr>)}</tbody>
        </table>
        <p className="text-xs text-stone-600">The median request is under 1.5 s. The 30 s tail was the database session pooler; this release
          moves to Supabase&apos;s transaction pooler, which removes that queue.</p>
      </section>

      <section className="card space-y-1">
        <h2 className="text-lg font-semibold">Cost</h2>
        <p className="text-sm"><b>₹0</b> on free tiers. At paid Gemini prices, about <b>$0.43 (≈ ₹36) per 1,000 queries</b>
          (measured: 349 LLM calls, 451,647 input + 15,233 output tokens for 410 queries). Embeddings are self-hosted and free.</p>
      </section>

      <section className="card space-y-1">
        <h2 className="text-lg font-semibold">Privacy by design</h2>
        <ul className="ml-5 list-disc space-y-1 text-sm">
          <li>We never store your name, phone number or Aadhaar. Only eligibility fields (state, age, income…) are used.</li>
          <li>Photos of documents, letters and screenshots are read once in memory and never saved.</li>
          <li>Your application tracker, documents checklist and plan ticks stay on your phone.</li>
          <li>WhatsApp numbers are stored only as a one-way keyed hash; helper batches keep a row number, never a name, and are deleted after 30 days.</li>
          <li>Group dashboards show only groups of 10 or more people, never individual rows.</li>
        </ul>
      </section>

      <p className="text-xs text-stone-500">Unofficial assistant. Final eligibility is decided by the department. Data: myScheme.gov.in, Govt. of India.
        {" "}<Link href="/" className="underline">Back to Haqdar</Link></p>
    </div>
  );
}

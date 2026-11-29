"use client";
// Rejection help: /grievance?slug=<scheme> -> common reasons + a CPGRAMS-ready complaint letter.
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { grievance } from "@/lib/api";
import type { GrievanceDraft } from "@/lib/types";

const ISSUES = ["rejected", "delayed", "not_paid", "other"] as const;

function Grievance() {
  const params = useSearchParams();
  const slug = params.get("slug") || "";
  const { lang, t } = usePrefs();
  const [issue, setIssue] = useState<(typeof ISSUES)[number]>("rejected");
  const [details, setDetails] = useState("");
  const [res, setRes] = useState<GrievanceDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [copied, setCopied] = useState(false);
  const label = { rejected: t.issueRejected, delayed: t.issueDelayed, not_paid: t.issueNotPaid, other: t.issueOther };

  async function run() {
    setBusy(true);
    setError(false);
    try {
      setRes(await grievance(slug, issue, details, lang === "hi" ? "hi" : "en"));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  if (!slug) return <p className="card">{t.notFound}</p>;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.grievanceTitle}</h1>
      <p className="text-sm text-stone-600">{t.grievanceHelp}</p>
      <div className="flex flex-wrap gap-2" role="group">
        {ISSUES.map((i) => (
          <button key={i} type="button" onClick={() => setIssue(i)} aria-pressed={issue === i}
            className={`btn-chip ${issue === i ? "bg-emerald-700 text-white" : ""}`}>{label[i]}</button>
        ))}
      </div>
      <label className="block text-sm">
        <span className="mb-1 block text-stone-600">{t.extraDetails}</span>
        <textarea value={details} onChange={(e) => setDetails(e.target.value)} rows={3} maxLength={1000}
          className="w-full rounded-xl border border-stone-300 p-3" />
      </label>
      <button type="button" className="btn-primary w-full py-3" disabled={busy} onClick={run}>
        {busy ? t.thinking : t.makeLetter}
      </button>
      {error && <p className="card text-rose-800">{t.errNetwork}</p>}
      {res && (
        <>
          <section className="card text-sm">
            <h2 className="font-semibold">{t.commonReasons}</h2>
            <ul className="ml-5 mt-1 list-disc space-y-0.5">{res.common_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          </section>
          <section className="card space-y-2">
            <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed">{res.letter}</pre>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary"
                onClick={() => navigator.clipboard.writeText(res.letter).then(() => setCopied(true))}>
                {copied ? t.copied : t.copyLetter}
              </button>
              <a href={res.file_at} target="_blank" rel="noopener noreferrer" className="btn-primary">{t.fileOnline} ↗</a>
            </div>
          </section>
          <section className="card text-sm">
            <h2 className="font-semibold">{t.nextSteps}</h2>
            <ol className="ml-5 mt-1 list-decimal space-y-0.5">{res.next_steps.map((s) => <li key={s}>{s}</li>)}</ol>
          </section>
        </>
      )}
    </div>
  );
}

export default function GrievancePage() {
  return <Suspense fallback={null}><Grievance /></Suspense>;
}

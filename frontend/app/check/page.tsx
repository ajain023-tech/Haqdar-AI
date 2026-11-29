"use client";
// Fake-scheme checker: paste a forwarded message -> official / similar / not found + scam warning signs.
import Link from "next/link";
import { useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { checkMessage } from "@/lib/api";
import type { CheckResult } from "@/lib/types";

const STYLE = {
  official: "border-emerald-300 bg-emerald-50 text-emerald-900",
  similar: "border-amber-300 bg-amber-50 text-amber-900",
  not_found: "border-rose-300 bg-rose-50 text-rose-900",
};

export default function CheckPage() {
  const { lang, t } = usePrefs();
  const [text, setText] = useState("");
  const [res, setRes] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function run() {
    if (text.trim().length < 3 || busy) return;
    setBusy(true);
    setError(false);
    try {
      setRes(await checkMessage(text, lang === "hi" ? "hi" : "en"));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const label = res && (res.verdict === "official" ? t.verdictOfficial
    : res.verdict === "similar" ? t.verdictSimilar : t.verdictNotFound);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.checkTitle}</h1>
      <p className="text-stone-600">{t.checkHelp}</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} maxLength={4000}
        placeholder={t.checkPlaceholder} className="w-full rounded-xl border border-stone-300 p-3" />
      <button type="button" onClick={run} disabled={busy || text.trim().length < 3} className="btn-primary w-full py-3">
        {busy ? t.thinking : t.checkButton}
      </button>
      {error && <p className="card text-rose-800">{t.errNetwork}</p>}
      {res && (
        <section className={`card space-y-3 border ${STYLE[res.verdict]}`}>
          <p className="text-lg font-bold">{res.verdict === "official" ? "✓" : "⚠"} {label}</p>
          <p>{res.advice}</p>
          {res.red_flags.length > 0 && (
            <div>
              <p className="font-medium">{t.redFlags}:</p>
              <ul className="ml-5 list-disc text-sm">{res.red_flags.map((f) => <li key={f}>{f}</li>)}</ul>
            </div>
          )}
          {res.matches.length > 0 && (
            <div>
              <p className="font-medium">{t.closest}:</p>
              <ul className="mt-1 space-y-1 text-sm">
                {res.matches.map((m) => (
                  <li key={m.slug}>
                    <Link href={`/scheme/${encodeURIComponent(m.slug)}`} className="font-medium underline">{m.name}</Link>
                    {m.state && m.state !== "ALL" ? ` · ${m.state}` : ""}
                    {m.source_url && <> · <a href={m.source_url} target="_blank" rel="noopener noreferrer" className="underline">{t.officialLink} ↗</a></>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

"use client";
// Helper mode for CSC / NGO workers: paste a CSV of beneficiaries -> one printable block per person.
import { useState } from "react";
import { MemberResultCard } from "@/components/MemberResultCard";
import { usePrefs } from "@/components/Prefs";
import { batchEligibility } from "@/lib/api";
import { parseCsv } from "@/lib/csv";
import type { Lang, MemberResult } from "@/lib/types";

const SAMPLE = `ref,state,age,gender,occupation,annual_income,bpl,social_category,marital_status,residence
1,Bihar,62,female,,60000,yes,SC,widowed,rural
2,Bihar,45,male,farmer,90000,yes,OBC,married,rural
3,Bihar,19,female,student,90000,yes,OBC,never_married,rural`;


export default function HelperPage() {
  const { lang, t } = usePrefs();
  const [csv, setCsv] = useState(SAMPLE);
  const [res, setRes] = useState<MemberResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function run() {
    const profiles = parseCsv(csv);
    if (!profiles.length) return;
    setBusy(true);
    setError(false);
    try {
      setRes(await batchEligibility(profiles, lang as Lang));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="no-print text-2xl font-bold">{t.helperTitle}</h1>
      <p className="no-print text-sm text-stone-600">{t.helperHelp}</p>
      <textarea value={csv} onChange={(e) => setCsv(e.target.value)} rows={8} spellCheck={false}
        className="no-print w-full rounded-xl border border-stone-300 p-3 font-mono text-xs" />
      <div className="no-print flex gap-2">
        <button type="button" className="btn-primary flex-1" disabled={busy} onClick={run}>
          {busy ? t.thinking : t.helperRun}
        </button>
        {res && <button type="button" className="btn-secondary" onClick={() => window.print()}>{t.print}</button>}
      </div>
      {error && <p className="card text-rose-800">{t.errNetwork}</p>}
      {res?.map((m, i) => <MemberResultCard key={i} m={m} title={`${t.person} ${m.ref ?? i + 1}`} />)}
    </div>
  );
}

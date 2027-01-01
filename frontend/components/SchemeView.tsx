"use client";
// Scheme detail + document checklist (client part of /scheme/[slug]). Ticks are stored on the device so they work offline.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { ApplicationSlip } from "@/components/ApplicationSlip";
import { CalendarButton, DocCheck, NearestOffice } from "@/components/SchemeActions";
import { formatDate, VerificationBadge } from "@/components/SchemeCard";
import { StuckFlow } from "@/components/StuckFlow";
import { TrackButton } from "@/components/TrackButton";
import { errorText, USE_MOCK } from "@/lib/api";
import { scheme as fetchScheme } from "@/lib/api";
import { FIELD_LABELS } from "@/lib/i18n";
import type { SchemeDetail } from "@/lib/types";

export function SchemeView() {
  const { slug } = useParams<{ slug: string }>();
  const { lang, t } = usePrefs();
  const [s, setS] = useState<SchemeDetail | null | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<Record<string, boolean>>({});
  const key = `haqdar.checklist.${slug}`;
  const [stuckOpen, setStuckOpen] = useState(false);
  useEffect(() => { if (location.hash === "#stuck") setStuckOpen(true); }, []);

  useEffect(() => {
    try { setDone(JSON.parse(localStorage.getItem(key) || "{}")); } catch { setDone({}); }
    // Cache the last good copy so the checklist opens offline.
    fetchScheme(slug)
      .then((d) => { setS(d); if (d) localStorage.setItem(`${key}.scheme`, JSON.stringify(d)); })
      .catch((e) => {
        const cached = localStorage.getItem(`${key}.scheme`);
        if (cached) setS(JSON.parse(cached));
        else setError(e ?? "error");
      });
  }, [slug, key]);

  function toggle(doc: string) {
    const next = { ...done, [doc]: !done[doc] };
    setDone(next);
    localStorage.setItem(key, JSON.stringify(next));
  }

  if (error != null) return <p className="card text-rose-800" role="alert">{errorText(error, lang)}</p>;
  if (s === undefined) return <p className="animate-pulse text-stone-500">{t.thinking}</p>;
  if (s === null) return <p className="card">{t.notFound}</p>;

  const docs = s.documents_required || [];
  const ticked = docs.filter((d) => done[d]).length;
  const name = lang === "hi" && s.name_hi ? s.name_hi : s.name;

  return (
    <div className="space-y-4">
      <Link href="/" className="text-sm text-emerald-800">← {t.back}</Link>
      <header className="space-y-2">
        <h1 className="text-2xl font-bold leading-tight">{name}</h1>
        {s.ministry && <p className="text-stone-600">{s.ministry}</p>}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <VerificationBadge value={s.verification} />
          <span className="text-stone-500">{t.lastChecked}: {formatDate(s.last_checked, lang)}</span>
        </div>
      </header>

      {s.closes_on && (
        <p className={`card font-medium ${s.closed ? "border-rose-300 bg-rose-50 text-rose-900" : "border-amber-300 bg-amber-50 text-amber-900"}`}>
          {s.closed ? t.closedOn : t.closesOn}: {formatDate(s.closes_on, lang)}
        </p>
      )}
      <CalendarButton slug={s.slug} deadline={s.closes_on} closed={s.closed} />
      {s.benefits && <p className="card text-stone-800">{s.benefits}</p>}

      {s.evidence && Object.keys(s.evidence).length > 0 && (
        <section className="card space-y-2">
          <h2 className="font-semibold">{t.officialRules}</h2>
          <ul className="space-y-2 text-sm">
            {Object.entries(s.evidence).map(([field, sentence]) => (
              <li key={field}>
                <span className="mr-1 rounded bg-emerald-100 px-1.5 py-0.5 text-xs font-medium text-emerald-900">
                  {field === "states" ? (lang === "hi" ? "राज्य" : "State") : FIELD_LABELS[field]?.[lang] ?? field}
                </span>
                <q className="text-stone-700">{sentence}</q>
              </li>
            ))}
          </ul>
          <p className="text-xs text-stone-500">{s.data_credit ?? t.credit}</p>
        </section>
      )}

      {s.apply_steps && s.apply_steps.length > 0 && (
        <section className="card space-y-3">
          <h2 className="font-semibold">{t.howToApply}</h2>
          {s.apply_steps.map((part, i) => (
            <div key={i}>
              {part.mode && (
                <p className="text-sm font-medium text-stone-700">
                  {part.mode.startsWith("Online") ? t.onlineApply : t.offlineApply}{part.mode.includes("CSC") ? " (CSC)" : ""}
                </p>
              )}
              <ol className="ml-5 mt-1 list-decimal space-y-1 text-sm">
                {part.steps.map((st, j) => <li key={j}>{st}</li>)}
              </ol>
            </div>
          ))}
        </section>
      )}

      <section className="card">
        <div className="flex items-baseline justify-between">
          <h2 className="font-semibold">{t.checklist}</h2>
          {docs.length > 0 && <span className="text-sm text-stone-500">{ticked}/{docs.length}</span>}
        </div>
        <p className="mt-1 text-sm text-stone-500">{t.checklistHelp}</p>
        <ul className="mt-3 space-y-2">
          {docs.map((d) => (
            <li key={d}>
              <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-stone-200 p-3 has-[:checked]:border-emerald-400 has-[:checked]:bg-emerald-50">
                <input type="checkbox" checked={!!done[d]} onChange={() => toggle(d)} className="h-6 w-6 accent-emerald-700" />
                <span className={done[d] ? "text-stone-500 line-through" : ""}>{d}</span>
              </label>
              <DocCheck slug={s.slug} doc={d} />
            </li>
          ))}
        </ul>
      </section>

      {!USE_MOCK && <ApplicationSlip slug={s.slug} />}

      <NearestOffice defaultState={s.state} />

      {!USE_MOCK && (
        <details className="card" id="stuck" open={stuckOpen}>
          <summary className="cursor-pointer font-semibold">
            {lang === "hi" ? "⏳ आवेदन अटका है? आगे के कदम और RTI" : "⏳ Application stuck? Next steps and RTI"}
          </summary>
          <div className="mt-3"><StuckFlow slug={s.slug} /></div>
        </details>
      )}

      <div className="flex flex-col gap-2">
        {s.source_url && (
          <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="btn-primary">{t.officialLink} ↗</a>
        )}
        <TrackButton slug={s.slug} name={s.name} amount={s.benefit_amount} />
        <Link href={`/grievance?slug=${encodeURIComponent(s.slug)}`} className="btn-secondary">{t.grievanceLink}</Link>
        <Link href={`/rejected?slug=${encodeURIComponent(s.slug)}`} className="btn-secondary">
          {lang === "hi" ? "क्या आपका आवेदन अस्वीकार हुआ? कारण समझें →" : "Was your application rejected? Decode the reason →"}
        </Link>
        {s.pdf_url && (
          <a href={s.pdf_url} target="_blank" rel="noopener noreferrer" className="btn-secondary">Guidelines (PDF) ↗</a>
        )}
      </div>
      <p className="text-xs text-stone-500">{s.data_credit ?? t.credit}</p>
    </div>
  );
}

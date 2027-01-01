"use client";
// Helping a person decide: Top 3 to apply for now, the one question that settles the most "maybe" schemes,
// and "Why this result" (every rule as ✅ / ❌ / ❓ next to the official sentence it comes from).
import Link from "next/link";
import { useState } from "react";
import { why } from "@/lib/api";
import { FIELD_LABELS, inr } from "@/lib/i18n";
import type { Check, FollowUp, Lang, Profile, TopPick } from "@/lib/types";
import { usePrefs } from "./Prefs";

const TX = {
  en: {
    top: "Top 3 to apply for now", topHelp: "Ranked by money you get, deadline and effort.",
    next: "One question that settles {n} schemes", nextSome: "Answer this to narrow down {n} “maybe” schemes",
    why: "Why this result?", official: "Show the official rule lines", loading: "Loading the official text…",
    ok: "meets", fail: "does not meet", unknown: "not known yet", officialLabel: "Official rule",
    year: "a year", month: "a month", yes: "Yes", no: "No",
  },
  hi: {
    top: "अभी इन 3 के लिए आवेदन करें", topHelp: "मिलने वाली राशि, आख़िरी तारीख़ और मेहनत के हिसाब से।",
    next: "एक सवाल, जिससे {n} योजनाएँ तय हो जाएँगी", nextSome: "इसका जवाब दें: {n} “शायद” योजनाएँ साफ़ होंगी",
    why: "यह नतीजा क्यों?", official: "आधिकारिक नियम की पंक्तियाँ देखें", loading: "आधिकारिक पाठ लोड हो रहा है…",
    ok: "शर्त पूरी", fail: "शर्त पूरी नहीं", unknown: "अभी पता नहीं", officialLabel: "आधिकारिक नियम",
    year: "सालाना", month: "हर महीने", yes: "हाँ", no: "नहीं",
  },
};
const ICON: Record<Check["status"], string> = { ok: "✅", fail: "❌", unknown: "❓" };

function tx(lang: string) { return lang === "hi" ? TX.hi : TX.en; }

/** "₹600 a month (₹7,200 a year)" when the official text states a monthly amount, else "≈ ₹X a year". */
export function Amount({ yearly, monthly }: { yearly?: number | null; monthly?: number | null }) {
  const { lang } = usePrefs();
  const s = tx(lang);
  if (!yearly) return null;
  return (
    <span className="text-sm font-semibold text-emerald-800">
      {monthly ? `${inr(monthly, lang)} ${s.month} (${inr(yearly, lang)} ${s.year})` : `≈ ${inr(yearly, lang)} ${s.year}`}
    </span>
  );
}

export function TopPicks({ top }: { top?: TopPick[] }) {
  const { lang } = usePrefs();
  const s = tx(lang);
  if (!top || !top.length) return null;
  return (
    <section data-testid="top-picks" className="card space-y-3 border-2 border-emerald-500">
      <div>
        <h2 className="text-lg font-bold text-emerald-900">⭐ {s.top}</h2>
        <p className="text-xs text-stone-500">{s.topHelp}</p>
      </div>
      <ol className="space-y-2">
        {top.slice(0, 3).map((p, i) => (
          <li key={p.slug} data-testid="pick" className="rounded-xl bg-emerald-50 p-3">
            <Link href={`/scheme/${encodeURIComponent(p.slug)}`} className="font-semibold text-emerald-900 underline">
              {i + 1}. {p.name}
            </Link>
            {p.value ? <span className="ml-2"><Amount yearly={p.value} /></span> : null}
            {p.why.length > 0 && <p className="text-xs text-stone-600">{p.why.join(" · ")}</p>}
            {p.reasons.length > 0 && <p className="text-sm text-stone-700">✅ {p.reasons.slice(0, 3).join(" · ")}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}

const OPTION_LABEL: Record<string, { en: string; hi: string }> = {
  yes: { en: "Yes", hi: "हाँ" }, no: { en: "No", hi: "नहीं" }, none: { en: "Never went to school", hi: "पढ़ाई नहीं" },
  primary: { en: "Primary", hi: "प्राथमिक" }, secondary: { en: "10th", hi: "10वीं" },
  higher_secondary: { en: "12th", hi: "12वीं" }, graduate: { en: "Graduate", hi: "स्नातक" },
  postgraduate: { en: "Post-graduate", hi: "स्नातकोत्तर" }, female: { en: "Female", hi: "महिला" }, male: { en: "Male", hi: "पुरुष" },
  rural: { en: "Village", hi: "गाँव" }, urban: { en: "Town / city", hi: "शहर" }, married: { en: "Married", hi: "विवाहित" },
  unmarried: { en: "Unmarried", hi: "अविवाहित" }, widowed: { en: "Widowed", hi: "विधवा / विधुर" }, divorced: { en: "Divorced", hi: "तलाकशुदा" },
};
const NUMBER_FIELDS = new Set(["age", "annual_income", "land_acres", "children", "girl_children"]);

/** Turn a quick-reply chip into a profile value. */
export function answerValue(field: string, option: string): Profile[keyof Profile] {
  if (option === "yes") return true as never;
  if (option === "no") return false as never;
  if (NUMBER_FIELDS.has(field)) return Number(option) as never;
  if (field === "marital_status" && option === "unmarried") return "never_married" as never;
  return option as never;
}

/** The smart next question: chips answer it in one tap; numbers get a box. */
export function NextQuestion({ fu, onAnswer }: { fu: FollowUp | null | undefined; onAnswer: (field: string, value: unknown) => void }) {
  const { lang } = usePrefs();
  const s = tx(lang);
  const [num, setNum] = useState("");
  if (!fu) return null;
  const head = fu.settles ? s.next.replace("{n}", String(fu.settles)) : s.nextSome.replace("{n}", String(fu.affects ?? ""));
  return (
    <section data-testid="next-question" className="card space-y-2 border-2 border-amber-400 bg-amber-50">
      <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">💡 {head}</p>
      <p className="text-lg font-semibold">{fu.question}</p>
      {fu.options ? (
        <div className="flex flex-wrap gap-2">
          {fu.options.map((o) => (
            <button key={o} type="button" className="btn-chip" onClick={() => onAnswer(fu.field, answerValue(fu.field, o))}>
              {OPTION_LABEL[o]?.[lang === "hi" ? "hi" : "en"] ?? o}
            </button>
          ))}
        </div>
      ) : (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (num.trim()) onAnswer(fu.field, NUMBER_FIELDS.has(fu.field) ? Number(num) : num.trim()); }}>
          <input value={num} onChange={(e) => setNum(e.target.value)} inputMode={NUMBER_FIELDS.has(fu.field) ? "numeric" : "text"}
            aria-label={fu.question} className="min-h-11 flex-1 rounded-xl border border-stone-300 px-3" />
          <button type="submit" className="btn-primary">OK</button>
        </form>
      )}
    </section>
  );
}

/** Every rule for one scheme as ✅ / ❌ / ❓; the official sentences load on demand (POST /why). */
export function WhyResult({ slug, checks, profile }: { slug: string; checks?: Check[]; profile: Profile }) {
  const { lang } = usePrefs();
  const s = tx(lang);
  const [rows, setRows] = useState<Check[] | null>(null);
  const [busy, setBusy] = useState(false);
  const shown = rows ?? checks ?? [];
  if (!shown.length && !rows) return null;
  return (
    <details className="mt-2 rounded-xl bg-stone-50 p-2 text-sm">
      <summary className="cursor-pointer font-medium text-stone-700">{s.why}</summary>
      <ul className="mt-2 space-y-1.5">
        {shown.map((c, i) => (
          <li key={i}>
            <span aria-label={s[c.status]}>{ICON[c.status]}</span>{" "}
            {c.field !== "_text" && FIELD_LABELS[c.field] ? <b>{FIELD_LABELS[c.field][lang === "hi" ? "hi" : "en"]}: </b> : null}
            {c.text}
            {c.official && c.official !== c.text && (
              <span className="mt-0.5 block border-l-2 border-emerald-500 pl-2 text-xs text-stone-600">
                {s.officialLabel}: “{c.official}”
              </span>
            )}
          </li>
        ))}
      </ul>
      {!rows && (
        <button type="button" className="btn-chip mt-2" disabled={busy}
          onClick={() => { setBusy(true); why(slug, profile, lang as Lang).then((d) => setRows(d.checks)).finally(() => setBusy(false)); }}>
          {busy ? s.loading : s.official}
        </button>
      )}
    </details>
  );
}

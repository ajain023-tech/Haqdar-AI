"use client";
// Result-page panels for the journey after "you are eligible": clashing schemes (F17), Document Unlock Map (F16),
// and the buttons into the plan (F15) and the 5-year forecast (F18).
import Link from "next/link";
import { useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { inr } from "@/lib/i18n";
import { documentsUnlock, documentTypes, loadHave, saveHave, stacking, type DocType, type StackResult, type UnlockResult } from "@/lib/journey";
import { encodeProfile } from "@/lib/share";
import type { Profile } from "@/lib/types";
import { usePrefs } from "./Prefs";

const L = {
  en: {
    plan: "📋 Make my plan", planHelp: "Step-by-step, week by week: which certificate first, where to go, what to carry.",
    future: "🔮 What's coming in the next 5 years", clashTitle: "Schemes that clash", officialRule: "Official rule",
    haveTitle: "Which documents do you already have?", haveHelp: "Tick what you have. Saved on this phone only.",
    unlocks: "unlocks {n} scheme(s)", perYear: "/yr", oneAway: "{n} need nothing else", where: "Where to get it",
    readyNow: "Ready to apply now ({n})", noMissing: "You have every document your schemes ask for. 🎉",
    alsoNeeds: "also needs", showSchemes: "Which schemes", officialPortal: "Official portal",
  },
  hi: {
    plan: "📋 मेरा प्लान बनाएँ", planHelp: "हफ़्ते-दर-हफ़्ते कदम: पहले कौन सा प्रमाण पत्र, कहाँ जाएँ, क्या ले जाएँ।",
    future: "🔮 अगले 5 साल में क्या मिलेगा", clashTitle: "जो योजनाएँ साथ नहीं मिलतीं", officialRule: "आधिकारिक नियम",
    haveTitle: "आपके पास कौन से दस्तावेज़ पहले से हैं?", haveHelp: "जो हैं उन पर टिक करें। सिर्फ़ इस फ़ोन में सेव।",
    unlocks: "{n} योजना(एँ) खुलेंगी", perYear: "/साल", oneAway: "{n} को और कुछ नहीं चाहिए", where: "कहाँ से बनवाएँ",
    readyNow: "अभी आवेदन के लिए तैयार ({n})", noMissing: "आपकी योजनाओं के सारे दस्तावेज़ आपके पास हैं। 🎉",
    alsoNeeds: "और चाहिए", showSchemes: "कौन सी योजनाएँ", officialPortal: "आधिकारिक पोर्टल",
  },
};

export function JourneyLinks({ profile }: { profile: Profile }) {
  const { lang } = usePrefs();
  const l = L[lang];
  const p = encodeProfile(profile);
  return (
    <div className="space-y-2">
      <Link href={`/plan?p=${p}`} className="btn-primary w-full text-lg">{l.plan}</Link>
      <p className="text-center text-xs text-stone-500">{l.planHelp}</p>
      <Link href={`/future?p=${p}`} className="btn-secondary w-full">{l.future}</Link>
    </div>
  );
}

export function ConflictsPanel({ profile }: { profile: Profile }) {
  const { lang } = usePrefs();
  const l = L[lang];
  const [res, setRes] = useState<StackResult | null>(null);
  useEffect(() => {
    let live = true;               // drop a reply in the previous language
    stacking(profile, lang).then((r) => { if (live) setRes(r); }).catch(() => { if (live) setRes(null); });
    return () => { live = false; };
  }, [profile, lang]);
  if (!res || !res.conflicts.length) return null;
  return (
    <section className="card space-y-2 border-amber-300 bg-amber-50">
      <h2 className="font-semibold text-amber-900">⚠ {l.clashTitle} ({res.conflicts.length})</h2>
      {res.conflicts.slice(0, 3).map((c) => (
        <div key={`${c.keep}-${c.drop}`} className="text-sm">
          <p className="font-medium text-amber-950">{c.message}</p>
          <p className="text-xs text-stone-600">{l.officialRule}{c.evidence_from_name ? ` (${c.evidence_from_name})` : ""}: <q>{c.evidence}</q></p>
        </div>
      ))}
    </section>
  );
}

export function DocumentsTab({ profile }: { profile: Profile }) {
  const { lang } = usePrefs();
  const l = L[lang];
  const [types, setTypes] = useState<DocType[]>([]);
  const [have, setHave] = useState<string[]>([]);
  const [res, setRes] = useState<UnlockResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;               // drop a reply in the previous language
    setHave(loadHave());
    documentTypes(lang).then((r) => { if (live) setTypes(r); }).catch((e) => { if (live) setErr(errorText(e, lang)); });
    return () => { live = false; };
  }, [lang]);
  useEffect(() => {
    let live = true;               // drop a reply for an older language / document list
    documentsUnlock(profile, have, lang).then((r) => { if (live) { setRes(r); setErr(null); } })
      .catch((e) => { if (live) setErr(errorText(e, lang)); });
    return () => { live = false; };
  }, [profile, have, lang]);

  function toggle(id: string) {
    const next = have.includes(id) ? have.filter((x) => x !== id) : [...have, id];
    setHave(next);
    saveHave(next);
  }

  return (
    <div className="space-y-3">
      <section className="card">
        <h2 className="font-semibold">{l.haveTitle}</h2>
        <p className="text-xs text-stone-500">{l.haveHelp}</p>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {types.map((d) => (
            <button key={d.id} type="button" onClick={() => toggle(d.id)} aria-pressed={have.includes(d.id)}
              className={`rounded-full border px-3 py-1 text-sm ${have.includes(d.id) ? "border-emerald-500 bg-emerald-100 text-emerald-900" : "border-stone-300 bg-white"}`}>
              {have.includes(d.id) ? "✓ " : ""}{d.label}
            </button>
          ))}
        </div>
      </section>
      {err && <p className="card text-rose-800">{err}</p>}
      {res && res.missing.length === 0 && <p className="card text-emerald-800">{l.noMissing}</p>}
      {res?.missing.map((r) => (
        <article key={r.doc_id} className="card space-y-1">
          <p className="text-lg font-semibold">📄 {r.label} → <span className="text-emerald-800">{l.unlocks.replace("{n}", String(r.schemes_unlocked))}
            {r.rupees_unlocked ? ` · ${inr(r.rupees_unlocked, lang)}${l.perYear}` : ""}</span></p>
          {r.completes > 0 && <p className="text-sm text-emerald-700">✓ {l.oneAway.replace("{n}", String(r.completes))}</p>}
          {r.where_to_get && (
            <p className="text-sm text-stone-700"><span className="font-medium">{l.where}:</span> {r.where_to_get.text}{" "}
              <a href={r.where_to_get.source_url} target="_blank" rel="noopener noreferrer" className="text-emerald-800 underline">{l.officialPortal} ↗</a></p>
          )}
          <details className="text-sm">
            <summary className="cursor-pointer text-stone-600">{l.showSchemes}</summary>
            <ul className="ml-4 mt-1 list-disc">
              {r.schemes.map((s) => (
                <li key={s.slug}><Link href={`/scheme/${encodeURIComponent(s.slug)}`} className="underline">{s.name}</Link>
                  {s.value ? ` · ${inr(s.value, lang)}` : ""}{s.also_needs.length ? ` (${l.alsoNeeds}: ${s.also_needs.length})` : ""}</li>
              ))}
            </ul>
          </details>
        </article>
      ))}
      {res && res.ready_now.length > 0 && (
        <details className="card text-sm">
          <summary className="cursor-pointer font-semibold text-emerald-800">✓ {l.readyNow.replace("{n}", String(res.ready_now.length))}</summary>
          <ul className="ml-4 mt-1 list-disc">{res.ready_now.slice(0, 30).map((s) => (
            <li key={s.slug}><Link href={`/scheme/${encodeURIComponent(s.slug)}`} className="underline">{s.name}</Link></li>))}</ul>
        </details>
      )}
    </div>
  );
}

"use client";
// Practice application or referral (last step of the voice journey). Facts and documents come from this phone;
// name, address, mobile and Aadhaar stay as [brackets]. Nothing is submitted anywhere.
import { useCallback, useEffect, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { ListenButton } from "@/components/VoiceInput";
import { errorText } from "@/lib/api";
import { loadHave } from "@/lib/journey";
import { applicationDraft, applicationPdf, type ApplicationDraft } from "@/lib/rights";
import { loadProfile } from "@/lib/share";

const L = {
  en: {
    title: "📝 Prepare my form", help: "A practice form with your facts, papers and next step. It is not sent anywhere.", make: "Prepare it",
    ready: "Rules met", gaps: "More facts needed", refer: "A person must check", refused: "Rule not met", ask: "Still to answer", docs: "Papers",
    where: "Where to get it", go: "Take this to", copy: "Copy text", copied: "Copied ✓", pdf: "📄 PDF (English)", source: "Official source",
  },
  hi: {
    title: "📝 मेरा फ़ॉर्म तैयार करें", help: "आपकी जानकारी, काग़ज़ और अगले कदम वाला अभ्यास फ़ॉर्म। यह कहीं भेजा नहीं जाता।", make: "तैयार करें",
    ready: "शर्तें पूरी", gaps: "और जानकारी चाहिए", refer: "किसी व्यक्ति को जाँचना होगा", refused: "शर्त पूरी नहीं", ask: "अभी बताना बाकी", docs: "काग़ज़",
    where: "कहाँ मिलेगा", go: "यहाँ ले जाएँ", copy: "टेक्स्ट कॉपी करें", copied: "कॉपी हो गया ✓", pdf: "📄 PDF (अंग्रेज़ी)", source: "आधिकारिक स्रोत",
  },
};
const TONE = { ready: "bg-emerald-100 text-emerald-900", gaps: "bg-amber-100 text-amber-900", refer: "bg-amber-100 text-amber-900", refused: "bg-rose-100 text-rose-900" };

export function ApplicationSlip({ slug }: { slug: string }) {
  const { lang } = usePrefs();
  const l = lang === "hi" ? L.hi : L.en;
  const [open, setOpen] = useState(false);
  const [res, setRes] = useState<ApplicationDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const make = useCallback(async () => {
    setBusy(true); setErr(null);
    try { setRes(await applicationDraft(slug, loadProfile() ?? {}, loadHave(), lang)); }
    catch (e) { setErr(errorText(e, lang)); } finally { setBusy(false); }
  }, [slug, lang]);

  useEffect(() => { if (location.hash === "#form") { setOpen(true); make(); } }, [make]);

  async function pdf() {
    setErr(null);
    try { await applicationPdf(slug, loadProfile() ?? {}, loadHave()); } catch (e) { setErr(errorText(e, lang)); }
  }
  async function copy() {
    if (!res?.draft) return;
    try { await navigator.clipboard.writeText(res.draft.text); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* blocked */ }
  }

  return (
    <details className="card" id="form" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">{l.title}</summary>
      <div className="mt-3 space-y-3">
        <p className="text-sm text-stone-600">{l.help}</p>
        <button type="button" className="btn-primary" onClick={make} disabled={busy}>{l.make}</button>
        {err && <p className="text-rose-800" role="alert">{err}</p>}
        {res && (
          <div className="space-y-3" role="status">
            <span className={`inline-block rounded-full px-3 py-1 text-sm font-semibold ${TONE[res.route]}`}>{l[res.route]}</span>
            <p className="text-lg">{res.spoken}</p>
            <ListenButton text={res.spoken} lang={lang} />
            {res.missing_info.length > 0 && (
              <div><p className="font-semibold">{l.ask}</p>
                <ul className="ml-5 list-disc text-sm">{res.missing_info.map((m) => <li key={m.field}>{m.question}</li>)}</ul></div>
            )}
            {res.draft && (
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-xl border border-dashed border-stone-400 p-3 text-sm">
                <dt className="col-span-2 font-semibold">{res.draft.title}</dt>
                {res.draft.fields.map((f) => <div key={f.label} className="contents"><dt className="text-stone-600">{f.label}</dt><dd>{f.value}</dd></div>)}
              </dl>
            )}
            {res.draft && res.documents.length > 0 && (
              <div><p className="font-semibold">{l.docs}</p>
                <ul className="space-y-1 text-sm">
                  {res.documents.map((d) => (
                    <li key={d.doc_id}>{d.have ? "✅" : "⬜"} {d.label}
                      {!d.have && d.where_to_get && <span className="block pl-6 text-stone-600">{l.where}: {d.where_to_get.text}</span>}</li>
                  ))}
                </ul></div>
            )}
            <div className="rounded-xl bg-stone-50 p-3 text-sm">
              <p><b>{l.go}:</b> {res.referral.to}</p><p>{res.referral.reason}</p>
              {res.referral.conditions.length > 0 && <ul className="ml-5 list-disc">{res.referral.conditions.map((c) => <li key={c}>{c}</li>)}</ul>}
            </div>
            <p className="text-sm font-medium text-amber-900">⚠ {res.warning}</p>
            <div className="flex flex-wrap gap-2">
              {res.draft && <button type="button" className="btn-secondary" onClick={copy}>{copied ? l.copied : l.copy}</button>}
              {res.draft && <button type="button" className="btn-secondary" onClick={pdf}>{l.pdf}</button>}
              {res.source_url && <a className="btn-secondary" href={res.source_url} target="_blank" rel="noopener noreferrer">{l.source} ↗</a>}
            </div>
          </div>
        )}
      </div>
    </details>
  );
}

"use client";
// Haqdar Plan (F15): /plan?p=<profile> -> POST /plan -> a week-by-week timeline with tick boxes (kept on this phone),
// plan PDF, one calendar file with every deadline, WhatsApp share (no personal data) and "read my plan aloud".
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { formatDate } from "@/components/SchemeCard";
import { errorText, speak } from "@/lib/api";
import { inr } from "@/lib/i18n";
import { downloadPost, loadHave, makePlan, planBody, type Plan, type PlanStep } from "@/lib/journey";
import { decodeProfile, encodeProfile, loadProfile } from "@/lib/share";

const L = {
  en: {
    title: "My Haqdar plan", making: "Making your plan…", week: "Week", total: "about {amt} a year", steps: "{n} steps",
    visits: "{n} office visits", weeks: "{n} weeks", pdf: "📄 Download plan PDF", ics: "📅 Add all deadlines to calendar",
    share: "Share on WhatsApp", read: "🔊 Read my plan aloud", stop: "■ Stop", where: "Where", carry: "Carry",
    lastDate: "Last date", official: "Official page", done: "{d} of {n} done", district: "Your district (optional, for the nearest office)",
    update: "Update", docsHint: "Tell us which documents you already have in the Documents tab of your results: the plan skips them.",
    clash: "We left out schemes that clash with better ones:", empty: "No steps yet: we need a few more details to find schemes for you.",
    back: "Back to results", nearest: "Nearest", shareText: "My Haqdar plan: {n} steps in {w} weeks to claim about {amt} a year in government schemes. Make yours:",
    noDeadline: "No deadlines in this plan.",
    askTitle: "First, tell us a little about yourself",
    askText: "Your plan is built from your details (state, age, work…). Nothing is stored on our servers.",
    askSaved: "Use my saved details", askChat: "Tell us in the chat", askSteps: "Answer step by step",
  },
  hi: {
    title: "मेरा हक़दार प्लान", making: "आपका प्लान बन रहा है…", week: "हफ़्ता", total: "लगभग {amt} सालाना", steps: "{n} कदम",
    visits: "{n} बार दफ़्तर जाना", weeks: "{n} हफ़्ते", pdf: "📄 प्लान PDF डाउनलोड करें", ics: "📅 सारी आख़िरी तारीख़ें कैलेंडर में जोड़ें",
    share: "WhatsApp पर भेजें", read: "🔊 मेरा प्लान सुनाएँ", stop: "■ रोकें", where: "कहाँ", carry: "साथ ले जाएँ",
    lastDate: "आख़िरी तारीख़", official: "आधिकारिक पेज", done: "{n} में से {d} पूरे", district: "आपका ज़िला (वैकल्पिक, नज़दीकी दफ़्तर के लिए)",
    update: "अपडेट करें", docsHint: "नतीजों के दस्तावेज़ टैब में बताएँ कि कौन से दस्तावेज़ आपके पास हैं: प्लान उन्हें छोड़ देगा।",
    clash: "जो योजनाएँ बेहतर योजनाओं से टकराती थीं, उन्हें छोड़ दिया:", empty: "अभी कोई कदम नहीं: योजनाएँ ढूँढने के लिए थोड़ी और जानकारी चाहिए।",
    back: "नतीजों पर वापस", nearest: "नज़दीकी", shareText: "मेरा हक़दार प्लान: {w} हफ़्तों में {n} कदम, सरकारी योजनाओं से लगभग {amt} सालाना। अपना प्लान बनाएँ:",
    noDeadline: "इस प्लान में कोई आख़िरी तारीख़ नहीं है।",
    askTitle: "पहले अपने बारे में थोड़ा बताइए",
    askText: "प्लान आपकी जानकारी (राज्य, उम्र, काम…) से बनता है। हम कुछ भी अपने सर्वर पर नहीं रखते।",
    askSaved: "मेरी सहेजी जानकारी इस्तेमाल करें", askChat: "चैट में बताइए", askSteps: "एक-एक सवाल का जवाब दें",
  },
};

function hashKey(s: string): string {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

/** /plan without a profile: ask for details instead of a dead end. */
function AskDetails({ l }: { l: (typeof L)["en"] }) {
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    const p = loadProfile();
    if (p && Object.keys(p).length) setSaved(`/plan?p=${encodeProfile(p)}`);
  }, []);
  return (
    <section data-testid="plan-ask" className="card space-y-3">
      <h1 className="text-xl font-bold">{l.askTitle}</h1>
      <p className="text-sm text-stone-600">{l.askText}</p>
      <div className="flex flex-col gap-2">
        {saved && <Link href={saved} className="btn-primary">{l.askSaved}</Link>}
        <Link href="/" className={saved ? "btn-secondary" : "btn-primary"}>💬 {l.askChat}</Link>
        <Link href="/sahayak" className="btn-secondary">🙋 {l.askSteps}</Link>
      </div>
    </section>
  );
}

function PlanView() {
  const params = useSearchParams();
  const { lang, t } = usePrefs();
  const l = L[lang];
  const profile = useMemo(() => decodeProfile(params.get("p")), [params]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [district, setDistrict] = useState("");
  const [done, setDone] = useState<Record<string, boolean>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const audio = useRef<HTMLAudioElement | null>(null);
  const doneKey = `haqdar.plan.done.${hashKey(params.get("p") || "")}`;

  function load(d = district) {
    if (!profile) return;
    setErr(null);
    makePlan(planBody(profile, loadHave(), lang, d)).then(setPlan).catch((e) => setErr(errorText(e, lang)));
  }

  useEffect(() => {
    try { setDone(JSON.parse(localStorage.getItem(doneKey) || "{}")); } catch { setDone({}); }
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get("p"), lang]);

  function toggle(id: string) {
    const next = { ...done, [id]: !done[id] };
    setDone(next);
    try { localStorage.setItem(doneKey, JSON.stringify(next)); } catch { /* storage blocked */ }
  }

  async function file(kind: "pdf" | "ics") {
    if (!profile) return;
    setMsg(null);
    try {
      await downloadPost(`/plan/${kind}`, planBody(profile, loadHave(), lang, district),
        kind === "pdf" ? "haqdar-plan.pdf" : "haqdar-plan-deadlines.ics");
    } catch (e) {
      setMsg(kind === "ics" && String(e).includes("404") ? l.noDeadline : errorText(e, lang));
    }
  }

  function share() {
    if (!plan) return;
    const text = l.shareText.replace("{n}", String(plan.summary.steps)).replace("{w}", String(plan.summary.weeks))
      .replace("{amt}", inr(plan.summary.total_per_year, lang));
    const link = `${window.location.origin}/`;    // the app, not this plan: the plan link would carry the profile
    window.open(`https://wa.me/?text=${encodeURIComponent(`${text} ${link}`)}`, "_blank", "noopener");
  }

  async function readAloud() {
    if (!plan) return;
    if (speaking) { audio.current?.pause(); window.speechSynthesis?.cancel(); setSpeaking(false); return; }
    const text = plan.weeks.map((w) => `${l.week} ${w.week}. ` + w.steps.map((s) => `${s.title}. ${s.why}.`).join(" ")).join(" ");
    setSpeaking(true);
    const url = await speak(text.slice(0, 1500), lang);
    if (url) {
      audio.current = new Audio(url);
      audio.current.onended = () => setSpeaking(false);
      void audio.current.play();
    } else if ("speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang === "hi" ? "hi-IN" : "en-IN";
      u.onend = () => setSpeaking(false);
      window.speechSynthesis.speak(u);
    } else {
      setSpeaking(false);
    }
  }

  if (!profile) return <AskDetails l={l} />;
  const total = plan?.steps.length ?? 0;
  const ticked = plan?.steps.filter((s) => done[s.id]).length ?? 0;

  return (
    <div className="space-y-4">
      <Link href={`/result?p=${params.get("p")}`} className="text-sm text-emerald-800">← {l.back}</Link>
      <h1 className="text-2xl font-bold">{l.title}</h1>
      {err && <p className="card text-rose-800">{err}</p>}
      {!plan && !err && <p className="animate-pulse text-stone-500">{l.making}</p>}
      {plan && (
        <>
          <div className="card bg-emerald-50">
            <p className="text-2xl font-bold text-emerald-900">{l.total.replace("{amt}", inr(plan.summary.total_per_year, lang))}</p>
            <p className="text-sm text-emerald-900">{l.steps.replace("{n}", String(plan.summary.steps))} · {l.weeks.replace("{n}", String(plan.summary.weeks))} · {l.visits.replace("{n}", String(plan.summary.office_visits))}</p>
            {total > 0 && (
              <div className="mt-2">
                <div className="h-2 overflow-hidden rounded-full bg-emerald-100"><div className="h-full bg-emerald-600" style={{ width: `${(100 * ticked) / total}%` }} /></div>
                <p className="mt-1 text-xs text-emerald-900">{l.done.replace("{d}", String(ticked)).replace("{n}", String(total))}</p>
              </div>
            )}
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <button type="button" className="btn-secondary" onClick={() => file("pdf")}>{l.pdf}</button>
            <button type="button" className="btn-secondary" onClick={() => file("ics")}>{l.ics}</button>
            <button type="button" className="btn-secondary" onClick={share}>🟢 {l.share}</button>
            <button type="button" className="btn-secondary" onClick={readAloud}>{speaking ? l.stop : l.read}</button>
          </div>
          {msg && <p className="text-sm text-amber-800">{msg}</p>}
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); load(district); }}>
            <input value={district} onChange={(e) => setDistrict(e.target.value)} placeholder={l.district}
              className="flex-1 rounded-xl border border-stone-300 p-2 text-sm" />
            <button className="btn-chip">{l.update}</button>
          </form>
          <p className="text-xs text-stone-500">{l.docsHint}</p>
          {plan.conflicts.length > 0 && (
            <details className="card text-sm">
              <summary className="cursor-pointer text-amber-900">⚠ {l.clash} {plan.conflicts.length}</summary>
              <ul className="mt-2 space-y-1">{plan.conflicts.slice(0, 5).map((c) => <li key={c.drop}>{c.message} <q className="text-xs text-stone-500">{c.evidence}</q></li>)}</ul>
            </details>
          )}
          {plan.steps.length === 0 && <p className="card">{l.empty}</p>}
          <ol className="relative space-y-6 border-l-2 border-emerald-200 pl-5">
            {plan.weeks.map((w) => (
              <li key={w.week}>
                <span className="absolute -left-[9px] mt-1 h-4 w-4 rounded-full border-2 border-white bg-emerald-600" />
                <h2 className="font-bold text-emerald-900">{l.week} {w.week} <span className="text-sm font-normal text-stone-500">· {formatDate(w.starts, lang)} – {formatDate(w.ends, lang)}</span></h2>
                <div className="mt-2 space-y-2">
                  {w.steps.map((s) => <Step key={s.id} s={s} done={!!done[s.id]} onToggle={() => toggle(s.id)} />)}
                </div>
              </li>
            ))}
          </ol>
          <p className="text-xs text-stone-500">{plan.note}</p>
        </>
      )}
    </div>
  );
}

function Step({ s, done, onToggle }: { s: PlanStep; done: boolean; onToggle: () => void }) {
  const { lang } = usePrefs();
  const l = L[lang];
  return (
    <article className={`card space-y-1 ${done ? "opacity-60" : ""} ${s.kind === "get_document" ? "border-sky-200" : ""}`}>
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" checked={done} onChange={onToggle} className="mt-1 h-6 w-6 shrink-0 accent-emerald-700" />
        <span>
          <span className={`block font-semibold ${done ? "line-through" : ""}`}>{s.kind === "get_document" ? "📄 " : "📝 "}{s.title}</span>
          <span className="block text-sm text-emerald-800">{s.why}</span>
        </span>
      </label>
      <div className="pl-9 text-sm text-stone-700">
        <p><span className="font-medium">{l.where}:</span> {s.where.mode === "online" ? "🌐 " : "🏢 "}{s.where.text}
          {s.where.office ? ` · ${l.nearest}: ${s.where.office.name}` : ""}</p>
        {s.carry.length > 0 && <p><span className="font-medium">{l.carry}:</span> {s.carry.join(", ")}</p>}
        {s.deadline && <p className="font-medium text-rose-800">{l.lastDate}: {formatDate(s.deadline, lang)}</p>}
        {s.notes?.map((n) => <p key={n} className="text-amber-800">⚠ {n}</p>)}
        <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="text-emerald-800 underline">{l.official} ↗</a>
      </div>
    </article>
  );
}

export default function PlanPage() {
  return <Suspense fallback={null}><PlanView /></Suspense>;
}

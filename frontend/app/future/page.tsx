"use client";
// Future Benefits Forecast (F18): /future?p=<profile> -> POST /forecast -> what opens / closes year by year,
// for you and family members (ages only), plus "what if" life events.
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { errorText } from "@/lib/api";
import { inr } from "@/lib/i18n";
import { forecast, type EventDiff, type Forecast, type ForecastChange, type Member } from "@/lib/journey";
import { decodeProfile } from "@/lib/share";

const EVENTS: { id: string; icon: string; en: string; hi: string }[] = [
  { id: "baby_born", icon: "👶", en: "A baby is born", hi: "बच्चे का जन्म" },
  { id: "child_school_entry", icon: "🎒", en: "Child starts school", hi: "बच्चा स्कूल जाने लगे" },
  { id: "child_class_9", icon: "📚", en: "Child reaches class 9", hi: "बच्चा कक्षा 9 में" },
  { id: "marriage", icon: "💍", en: "Marriage", hi: "शादी" },
  { id: "spouse_death", icon: "🕯️", en: "Spouse passes away", hi: "पति/पत्नी का निधन" },
  { id: "turning_60", icon: "🧓", en: "Turning 60", hi: "60 साल के हों" },
  { id: "job_loss", icon: "💼", en: "Losing a job", hi: "नौकरी छूटना" },
  { id: "disability", icon: "♿", en: "Disability", hi: "दिव्यांगता" },
];

const L = {
  en: { title: "What's coming for you", help: "Schemes that open up or close as you and your family grow older.",
        opens: "Opens", closes: "Closes", age: "at age", inYears: "in {n} yr", nothing: "No changes found in the next {n} years.",
        family: "Family members (age only, no names)", add: "+ Add child / member", who: "Who (e.g. Daughter)", ageL: "Age",
        girl: "Girl", boy: "Boy", run: "Update", events: "What if…", eventHelp: "Tap a life event to see what changes.",
        evOpens: "These schemes open up", evCloses: "These stop", evChild: "For the child", evNone: "Nothing changes for you.",
        closeWarn: "Apply before then", back: "Back to results", years: "Years ahead" },
  hi: { title: "आगे आपके लिए क्या है", help: "आपकी और परिवार की उम्र बढ़ने के साथ कौन सी योजनाएँ खुलेंगी या बंद होंगी।",
        opens: "खुलेगी", closes: "बंद होगी", age: "उम्र", inYears: "{n} साल में", nothing: "अगले {n} साल में कोई बदलाव नहीं मिला।",
        family: "परिवार के सदस्य (सिर्फ़ उम्र, नाम नहीं)", add: "+ बच्चा / सदस्य जोड़ें", who: "कौन (जैसे बेटी)", ageL: "उम्र",
        girl: "लड़की", boy: "लड़का", run: "अपडेट करें", events: "अगर…", eventHelp: "कोई घटना चुनें और देखें क्या बदलेगा।",
        evOpens: "ये योजनाएँ खुलेंगी", evCloses: "ये बंद होंगी", evChild: "बच्चे के लिए", evNone: "आपके लिए कुछ नहीं बदलेगा।",
        closeWarn: "उससे पहले आवेदन करें", back: "नतीजों पर वापस", years: "कितने साल आगे" },
};

function FutureView() {
  const params = useSearchParams();
  const { lang, t } = usePrefs();
  const l = L[lang];
  const profile = useMemo(() => decodeProfile(params.get("p")), [params]);
  const [members, setMembers] = useState<Member[]>([]);
  const [years, setYears] = useState(5);
  const [data, setData] = useState<Forecast | null>(null);
  const [ev, setEv] = useState<EventDiff | null>(null);
  const [evId, setEvId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [loaded, setLoaded] = useState(false);
  useEffect(() => {        // family ages saved on this phone (demo stories set them too)
    try { const m = JSON.parse(localStorage.getItem("haqdar.future.members") || "[]"); if (Array.isArray(m)) setMembers(m); } catch { /* none */ }
    const e = params.get("event");
    if (e) setEvId(e);
    setLoaded(true);
  }, [params]);
  useEffect(() => { if (loaded) try { localStorage.setItem("haqdar.future.members", JSON.stringify(members)); } catch { /* blocked */ } }, [members, loaded]);

  const seq = useRef(0);
  function run(event: string | null = null, list: Member[] = members) {
    if (!profile) return;
    setErr(null);
    const clean = list.filter((m) => m.age !== undefined && !Number.isNaN(m.age));
    const mine = ++seq.current;    // only the newest request may set the result (no reply in an older language)
    forecast(profile, clean, years, event, lang).then((r) => { if (mine === seq.current) { setData(r); setEv(r.event); } })
      .catch((e) => { if (mine === seq.current) setErr(errorText(e, lang)); });
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (loaded) run(evId); }, [params.get("p"), lang, loaded]);

  if (!profile) return <p className="card">{t.notFound}</p>;

  return (
    <div className="space-y-4">
      <Link href={`/result?p=${params.get("p")}`} className="text-sm text-emerald-800">← {l.back}</Link>
      <h1 className="text-2xl font-bold">🔮 {l.title}</h1>
      <p className="text-sm text-stone-600">{l.help}</p>

      <details className="card text-sm">
        <summary className="cursor-pointer font-semibold">{l.family} ({members.length})</summary>
        <div className="mt-2 space-y-2">
          {members.map((m, i) => (
            <div key={i} className="flex flex-wrap gap-2">
              <input value={m.label ?? ""} maxLength={40} placeholder={l.who} className="flex-1 rounded-xl border border-stone-300 p-2"
                onChange={(e) => setMembers(members.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
              <input type="number" min={0} max={120} value={m.age ?? ""} placeholder={l.ageL} className="w-20 rounded-xl border border-stone-300 p-2"
                onChange={(e) => setMembers(members.map((x, j) => (j === i ? { ...x, age: e.target.value === "" ? undefined : Number(e.target.value) } : x)))} />
              <select value={m.gender ?? ""} className="rounded-xl border border-stone-300 p-2"
                onChange={(e) => setMembers(members.map((x, j) => (j === i ? { ...x, gender: (e.target.value || undefined) as Member["gender"] } : x)))}>
                <option value="">—</option><option value="female">{l.girl}</option><option value="male">{l.boy}</option>
              </select>
              <button type="button" className="btn-chip" onClick={() => setMembers(members.filter((_, j) => j !== i))}>✕</button>
            </div>
          ))}
          <button type="button" className="btn-chip" onClick={() => setMembers([...members, {}])}>{l.add}</button>
          <label className="flex items-center gap-2">{l.years}
            <input type="range" min={1} max={10} value={years} onChange={(e) => setYears(Number(e.target.value))} className="accent-emerald-700" /> {years}
          </label>
          <button type="button" className="btn-primary w-full" onClick={() => run(evId)}>{l.run}</button>
        </div>
      </details>

      {err && <p className="card text-rose-800">{err}</p>}
      {data && data.timeline.length === 0 && <p className="card">{l.nothing.replace("{n}", String(data.years))}</p>}
      {data && data.timeline.length > 0 && (
        <div className="-mx-4 overflow-x-auto px-4 pb-2">
          <ol className="flex min-w-max gap-3">
            {data.timeline.map((y) => (
              <li key={y.year} className="w-64 shrink-0">
                <p className="mb-2 border-b-4 border-emerald-500 pb-1 text-lg font-bold text-emerald-900">{y.year}</p>
                <div className="space-y-2">{y.changes.slice(0, 8).map((c) => <ChangeCard key={`${c.who}-${c.slug}-${c.change}`} c={c} />)}</div>
              </li>
            ))}
          </ol>
        </div>
      )}

      <section className="card space-y-3">
        <h2 className="font-semibold">{l.events}</h2>
        <p className="text-xs text-stone-500">{l.eventHelp}</p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {EVENTS.map((e) => (
            <button key={e.id} type="button" aria-pressed={evId === e.id}
              onClick={() => { const next = evId === e.id ? null : e.id; setEvId(next); run(next); }}
              className={`flex flex-col items-center rounded-xl border p-3 text-sm ${evId === e.id ? "border-emerald-500 bg-emerald-50" : "border-stone-200 bg-white"}`}>
              <span className="text-3xl" aria-hidden>{e.icon}</span>{lang === "hi" ? e.hi : e.en}
            </button>
          ))}
        </div>
        {evId && ev && (
          <div className="space-y-2 text-sm">
            {!ev.changed && <p>{l.evNone}</p>}
            {ev.opens.length > 0 && <Group title={`✅ ${l.evOpens} (${ev.opens.length})`} items={ev.opens} />}
            {ev.closes.length > 0 && <Group title={`⛔ ${l.evCloses} (${ev.closes.length})`} items={ev.closes} />}
            {ev.for_child.map((g, i) => <Group key={i} title={`👶 ${l.evChild}${g.gender ? ` (${g.gender === "female" ? l.girl : l.boy})` : ""}`} items={g.opens} />)}
          </div>
        )}
      </section>
      {data && <p className="text-xs text-stone-500">{data.note}</p>}
    </div>
  );
}

function ChangeCard({ c }: { c: ForecastChange }) {
  const { lang } = usePrefs();
  const l = L[lang];
  const open = c.change === "opens";
  return (
    <Link href={`/scheme/${encodeURIComponent(c.slug)}`}
      className={`card block p-3 text-sm ${open ? "border-emerald-300" : "border-rose-300 bg-rose-50"}`}>
      <p className={`text-xs font-semibold ${open ? "text-emerald-800" : "text-rose-800"}`}>{open ? "✅ " + l.opens : "⛔ " + l.closes} · {c.who}, {l.age} {c.at_age}</p>
      <p className="font-medium">{c.name}</p>
      {c.value > 0 && <p className="text-emerald-800">{inr(c.value, lang)}/yr</p>}
      {!open && <p className="text-xs text-rose-800">{l.closeWarn}</p>}
    </Link>
  );
}

function Group({ title, items }: { title: string; items: ForecastChange[] }) {
  const { lang } = usePrefs();
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="ml-4 list-disc">
        {items.slice(0, 10).map((i) => (
          <li key={i.slug}><Link href={`/scheme/${encodeURIComponent(i.slug)}`} className="underline">{i.name}</Link>{i.value ? ` · ${inr(i.value, lang)}` : ""}</li>
        ))}
      </ul>
    </div>
  );
}

export default function FuturePage() {
  return <Suspense fallback={null}><FutureView /></Suspense>;
}

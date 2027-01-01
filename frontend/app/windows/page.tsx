"use client";
// Portal Window Tracker (F22): registration / correction / renewal / eKYC windows with their official notices.
import { useEffect, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { formatDate } from "@/components/SchemeCard";
import { errorText } from "@/lib/api";
import { portalWindows, type PortalWindow } from "@/lib/rights";
import { loadProfile } from "@/lib/share";

const BADGE: Record<PortalWindow["status"], string> = {
  open: "bg-emerald-100 text-emerald-900", opens_soon: "bg-sky-100 text-sky-900", upcoming: "bg-stone-100 text-stone-700",
  not_announced: "bg-stone-100 text-stone-600", closed: "bg-rose-50 text-rose-800",
};
const STATUS = {
  en: { open: "Open now", opens_soon: "Opens soon", upcoming: "Upcoming", not_announced: "Date not announced", closed: "Closed" },
  hi: { open: "अभी खुला", opens_soon: "जल्द खुलेगा", upcoming: "आगे खुलेगा", not_announced: "तारीख़ घोषित नहीं", closed: "बंद" },
};

export default function WindowsPage() {
  const { lang } = usePrefs();
  const hi = lang === "hi";
  const [state, setState] = useState<string>("");
  const [rows, setRows] = useState<PortalWindow[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { setState(loadProfile()?.state ?? ""); }, []);
  useEffect(() => {
    let live = true;               // drop a reply in the previous language
    portalWindows(state || null, lang).then((r) => { if (live) setRows(r.windows); })
      .catch((e) => { if (live) setErr(errorText(e, lang)); });
    return () => { live = false; };
  }, [state, lang]);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{hi ? "पोर्टल कब खुलेंगे" : "When portals open"}</h1>
      <p className="text-stone-600">
        {hi ? "छात्रवृत्ति और योजना पोर्टल साल में कुछ हफ़्ते ही पंजीकरण और सुधार के लिए खुलते हैं। तारीख़ें सिर्फ़ आधिकारिक सूचना से ली गई हैं।"
            : "Scholarship and scheme portals open for registration and corrections for only a few weeks a year. Dates come only from official notices."}
      </p>
      <label className="block text-sm">
        {hi ? "राज्य" : "State"}
        <input value={state} onChange={(e) => setState(e.target.value)} placeholder={hi ? "जैसे Uttar Pradesh" : "e.g. Uttar Pradesh"}
          className="mt-1 block w-full rounded-xl border border-stone-300 p-2" />
      </label>
      {err && <p className="card text-rose-800">{err}</p>}
      {rows && rows.length === 0 && <p className="card">{hi ? "अभी कोई विंडो नहीं।" : "No windows listed yet."}</p>}
      <ul className="space-y-2">
        {rows?.map((w) => (
          <li key={w.key} className="card space-y-1">
            <div className="flex items-start justify-between gap-2">
              <p className="font-semibold">{w.title}</p>
              <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${BADGE[w.status]}`}>{STATUS[hi ? "hi" : "en"][w.status]}</span>
            </div>
            <p className="text-sm text-stone-600">{w.portal} · {w.kind_label}{w.state !== "ALL" ? ` · ${w.state}` : ""}</p>
            <p className="text-sm">
              {w.opens ? `${hi ? "खुलता है" : "Opens"} ${formatDate(w.opens, lang)}` : hi ? "खुलने की तारीख़ घोषित नहीं" : "Opening date not announced"}
              {w.closes ? ` · ${hi ? "बंद" : "Closes"} ${formatDate(w.closes, lang)}` : ""}
              {w.days_left != null ? ` · ${w.days_left} ${hi ? "दिन बाकी" : "days left"}` : ""}
            </p>
            <p className="text-xs text-stone-500">
              <a href={w.source_url} target="_blank" rel="noopener noreferrer" className="underline">{hi ? "आधिकारिक सूचना" : "Official notice"} ↗</a>
              {w.last_checked && ` · ${hi ? "जाँचा" : "checked"} ${formatDate(w.last_checked, lang)}`}
              {w.stale && (hi ? " · ⚠ पेज बदला है, दोबारा जाँच बाकी" : " · ⚠ page changed, awaiting re-check")}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

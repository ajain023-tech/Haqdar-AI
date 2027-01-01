"use client";
// Browse every scheme: filter by state, category and words in the name.
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { errorText, schemeList } from "@/lib/api";
import { STATES } from "@/lib/states";

type Row = { slug: string; name: string; state: string | null; category: string | null };
const PAGE = 50;

export default function BrowsePage() {
  const { lang, t } = usePrefs();
  const [state, setState] = useState("");
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    setRows(null);
    setShown(PAGE);
    schemeList(state || undefined).then(setRows).catch((e) => setError(e ?? "error"));
  }, [state]);

  const categories = useMemo(() => [...new Set((rows || []).map((r) => r.category).filter(Boolean) as string[])].sort(), [rows]);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const list = (rows || []).filter((r) => (!category || r.category === category) &&
    words.every((w) => r.name.toLowerCase().includes(w)));

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.browseTitle}</h1>
      <div className="grid grid-cols-2 gap-2">
        <select className="rounded-lg border border-stone-300 px-2 py-2" value={state} onChange={(e) => setState(e.target.value)}>
          <option value="">{t.allIndia}</option>
          {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select className="rounded-lg border border-stone-300 px-2 py-2" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">{t.allCategories}</option>
          {categories.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ")}</option>)}
        </select>
        <input className="col-span-2 rounded-lg border border-stone-300 px-3 py-2" placeholder={t.searchNames}
          value={q} onChange={(e) => { setQ(e.target.value); setShown(PAGE); }} />
      </div>
      {error != null && <p className="card text-rose-800" role="alert">{errorText(error, lang)}</p>}
      {!rows && error == null && <p className="animate-pulse text-stone-500">{t.thinking}</p>}
      {rows && <p className="text-sm text-stone-500">{list.length.toLocaleString(lang === "hi" ? "hi-IN" : "en-IN")} {t.colSchemes}</p>}
      <ul className="divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white">
        {list.slice(0, shown).map((r) => (
          <li key={r.slug} className="px-3 py-2">
            <Link href={`/scheme/${encodeURIComponent(r.slug)}`} className="font-medium text-emerald-900 hover:underline">{r.name}</Link>
            <span className="block text-xs text-stone-500">
              {r.state === "ALL" ? t.central : r.state}{r.category ? ` · ${r.category.replace(/_/g, " ")}` : ""}
            </span>
          </li>
        ))}
      </ul>
      {list.length > shown && (
        <button type="button" className="btn-secondary w-full" onClick={() => setShown(shown + PAGE)}>{t.showMore}</button>
      )}
    </div>
  );
}

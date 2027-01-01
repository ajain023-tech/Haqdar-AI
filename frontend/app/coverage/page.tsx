"use client";
// Coverage dashboard: schemes loaded per state, how many have checkable rules, how many are hand-verified.
import { useEffect, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { coverage, errorText } from "@/lib/api";
import type { Coverage } from "@/lib/types";

export default function CoveragePage() {
  const { lang, t } = usePrefs();
  const [data, setData] = useState<Coverage | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => { coverage().then(setData).catch((e) => setError(e ?? "error")); }, []);
  const n = (x: number) => x.toLocaleString(lang === "hi" ? "hi-IN" : "en-IN");

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.coverageTitle}</h1>
      <p className="text-sm text-stone-600">{t.coverageHelp}</p>
      {error != null && <p className="card text-rose-800" role="alert">{errorText(error, lang)}</p>}
      {!data && error == null && <p className="animate-pulse text-stone-500">{t.thinking}</p>}
      {data && (
        <>
          <div className="card">
            <p className="text-3xl font-bold text-emerald-800">{n(data.total.schemes)}</p>
            <p className="text-sm text-stone-600">
              {data.official_total ? t.ofOfficial.replace("{n}", n(data.official_total)) + " · " : ""}
              {n(data.states_covered)} {t.colState} · {n(data.total.with_rules)} {t.colRules}
            </p>
          </div>
          <div className="card overflow-x-auto p-0">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-stone-600">
                <tr>
                  <th className="px-3 py-2">{t.colState}</th>
                  <th className="px-3 py-2 text-right">{t.colSchemes}</th>
                  <th className="px-3 py-2 text-right">{t.colRules}</th>
                  <th className="px-3 py-2 text-right">{t.colVerified}</th>
                </tr>
              </thead>
              <tbody>
                {data.states.map((r) => (
                  <tr key={r.state} className="border-t border-stone-100">
                    <td className="px-3 py-1.5">{r.state === "Central" ? t.central : r.state}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{n(r.schemes)}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {n(r.with_rules)} <span className="text-stone-400">({Math.round((100 * r.with_rules) / Math.max(r.schemes, 1))}%)</span>
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{n(r.verified)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

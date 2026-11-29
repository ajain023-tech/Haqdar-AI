"use client";
// "Money you may be missing" banner + document readiness for the eligible schemes on a result page.
import { useEffect, useMemo, useState } from "react";
import { inr } from "@/lib/i18n";
import type { EligibilityItem, Money } from "@/lib/types";
import { usePrefs } from "./Prefs";

const DOCS_KEY = "haqdar.docs.have";

export function MoneyBanner({ money }: { money?: Money | null }) {
  const { lang, t } = usePrefs();
  if (!money || (!money.eligible_total && !money.maybe_total)) return null;
  return (
    <section className="card border-emerald-300 bg-emerald-50">
      {money.eligible_total > 0 && (
        <p className="text-lg">
          {t.moneyTitle}{" "}
          <span className="text-2xl font-bold text-emerald-800">{inr(money.eligible_total, lang)}</span>{" "}
          {t.perYear} {money.eligible_schemes} {t.schemesWord}
        </p>
      )}
      {money.maybe_total > 0 && (
        <p className="mt-1 text-sm text-stone-700">
          {t.moneyMaybe.replace("{amt}", inr(money.maybe_total, lang)).replace("{n}", String(money.maybe_schemes))}
        </p>
      )}
      <p className="mt-2 text-xs text-stone-500">{t.moneyNote}</p>
    </section>
  );
}

function norm(d: string): string {
  return d.toLowerCase().replace(/[^a-zऀ-ॿ ]/g, " ").replace(/\s+/g, " ").trim();
}

/** Tick the documents you have (saved on this device); see which eligible schemes you can apply to now. */
export function DocumentReadiness({ schemes }: { schemes: EligibilityItem[] }) {
  const { t } = usePrefs();
  const [have, setHave] = useState<Record<string, boolean>>({});
  useEffect(() => {
    try { setHave(JSON.parse(localStorage.getItem(DOCS_KEY) || "{}")); } catch { setHave({}); }
  }, []);
  const toggle = (k: string) => {
    const next = { ...have, [k]: !have[k] };
    setHave(next);
    localStorage.setItem(DOCS_KEY, JSON.stringify(next));
  };

  const eligible = schemes.filter((s) => s.verdict === "eligible" && (s.documents_required || []).length);
  // Most-needed documents first: each counted once per scheme.
  const docs = useMemo(() => {
    const count = new Map<string, { label: string; n: number }>();
    for (const s of eligible) {
      for (const d of new Set((s.documents_required || []).map(norm))) {
        const label = (s.documents_required || []).find((x) => norm(x) === d) || d;
        const cur = count.get(d) || { label, n: 0 };
        cur.n += 1;
        count.set(d, cur);
      }
    }
    return [...count.entries()].sort((a, b) => b[1].n - a[1].n).slice(0, 15);
  }, [eligible]);

  if (!eligible.length) return null;
  const ready = eligible.filter((s) => (s.documents_required || []).every((d) => have[norm(d)]));
  const blocked = eligible.filter((s) => !ready.includes(s));

  return (
    <section className="card space-y-3">
      <div>
        <h2 className="font-semibold">{t.readyTitle}</h2>
        <p className="text-sm text-stone-600">{t.readyHelp}</p>
      </div>
      <ul className="flex flex-wrap gap-2">
        {docs.map(([k, { label, n }]) => (
          <li key={k}>
            <label className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1 text-sm ${have[k] ? "border-emerald-400 bg-emerald-50" : "border-stone-300"}`}>
              <input type="checkbox" checked={!!have[k]} onChange={() => toggle(k)} />
              {label} <span className="text-xs text-stone-500">×{n}</span>
            </label>
          </li>
        ))}
      </ul>
      {ready.length > 0 && (
        <p className="text-sm"><span className="font-medium text-emerald-800">{t.readyNow} ({ready.length}):</span>{" "}
          {ready.slice(0, 8).map((s) => s.name).join(" · ")}</p>
      )}
      {blocked.length > 0 && (
        <div className="text-sm">
          <p className="font-medium text-amber-800">{t.getFirst}:</p>
          <ul className="mt-1 space-y-0.5">
            {blocked.slice(0, 6).map((s) => (
              <li key={s.slug}>{s.name}: {(s.documents_required || []).filter((d) => !have[norm(d)]).join(", ")}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

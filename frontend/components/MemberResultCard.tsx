"use client";
// One person's schemes (family view, helper mode). Prints as one block per person.
import Link from "next/link";
import { inr } from "@/lib/i18n";
import type { MemberResult } from "@/lib/types";
import { usePrefs } from "./Prefs";

export function MemberResultCard({ m, title }: { m: MemberResult; title: string }) {
  const { lang, t } = usePrefs();
  return (
    <section className="card print-block space-y-2">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-semibold">{title}</h2>
        {m.money.eligible_total > 0 && (
          <span className="text-sm font-semibold text-emerald-800">≈ {inr(m.money.eligible_total, lang)}</span>
        )}
      </div>
      <p className="text-xs text-stone-500">
        {t.eligible}: {m.counts.eligible} · {t.maybe}: {m.counts.maybe}
      </p>
      {m.eligible.length > 0 && (
        <ul className="space-y-1 text-sm">
          {m.eligible.map((s) => (
            <li key={s.slug}>
              ✓ <Link href={`/scheme/${encodeURIComponent(s.slug)}`} className="font-medium underline">{s.name}</Link>
              {s.benefit_amount ? <span className="text-emerald-800"> · {inr(s.benefit_amount, lang)}</span> : null}
              {s.closes_on ? <span className="text-amber-800"> · {t.closesOn} {s.closes_on}</span> : null}
              {s.documents_required && s.documents_required.length > 0 && (
                <span className="block text-xs text-stone-500">{t.documents}: {s.documents_required.slice(0, 5).join(", ")}</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {m.maybe.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-amber-800">{t.maybe} ({m.counts.maybe})</summary>
          <ul className="mt-1 space-y-0.5">
            {m.maybe.slice(0, 10).map((s) => <li key={s.slug}>? {s.name}</li>)}
          </ul>
        </details>
      )}
    </section>
  );
}

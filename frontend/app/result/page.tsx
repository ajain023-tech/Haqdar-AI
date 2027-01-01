"use client";
// Shareable result: /result?p=<base64url profile>&l=<hi|en> -> POST /eligibility -> ranked scheme list.
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AlertsOptIn } from "@/components/AlertsOptIn";
import { Amount, NextQuestion, TopPicks, WhyResult } from "@/components/Decide";
import { FeedbackButton } from "@/components/FeedbackButton";
import { ConflictsPanel, DocumentsTab, JourneyLinks } from "@/components/JourneyPanels";
import { usePrefs } from "@/components/Prefs";
import { DocumentReadiness, MoneyBanner } from "@/components/ResultExtras";
import { SaveAndQr, WhatIf, WhyNot } from "@/components/ResultTools";
import { formatDate, VerificationBadge } from "@/components/SchemeCard";
import { eligibility, errorText } from "@/lib/api";
import { FIELD_LABELS } from "@/lib/i18n";
import { decodeProfile, encodeProfile } from "@/lib/share";
import type { EligibilityResponse, Verdict } from "@/lib/types";

const ORDER: Verdict[] = ["eligible", "maybe", "no"];

function Result() {
  const params = useSearchParams();
  const router = useRouter();
  const { lang, setLang, t } = usePrefs();
  const [data, setData] = useState<EligibilityResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [showEligible, setShowEligible] = useState(false);   // top 3 + one question first; full lists on request
  const [showMaybe, setShowMaybe] = useState(false);
  const [offlineReady, setOfflineReady] = useState(false);
  const [tab, setTab] = useState<"schemes" | "documents">(params.get("tab") === "documents" ? "documents" : "schemes");
  useEffect(() => { if (params.get("tab") === "documents") setTab("documents"); }, [params]);
  const profile = decodeProfile(params.get("p"));

  useEffect(() => {
    const l = params.get("l");
    if (l === "hi" || l === "en") setLang(l);
  }, [params, setLang]);

  useEffect(() => {
    if (!profile) return;
    let live = true;                 // a reply for an older language / profile must not overwrite a newer one
    setData(null);
    setError(null);
    eligibility(profile, lang).then((d) => {
      if (!live) return;
      setData(d);
      if (d.money) import("@/lib/tracker").then((m) => m.rememberEligibleTotal(d.money?.eligible_total ?? 0));
      if (!d.offline) import("@/lib/offline").then((m) => m.primeOffline(profile.state))   // ready for next time offline
        .then(() => import("@/lib/offline")).then((m) => setOfflineReady(!!m.offlineMeta())).catch(() => undefined);
    }).catch((e) => { if (live) setError(e ?? "error"); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get("p"), lang]);

  if (!profile) return <p className="card">{t.notFound}</p>;

  // the smart next question: one tap updates the profile and re-checks every scheme
  function answer(field: string, value: unknown) {
    const next = { ...profile, [field]: value };
    router.replace(`/result?p=${encodeProfile(next)}&l=${lang}`, { scroll: false });
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.resultTitle}</h1>
      <div className="card text-sm">
        <p className="font-medium">{t.profileTitle}:</p>
        <ul className="mt-1 flex flex-wrap gap-1.5">
          {Object.entries(profile).map(([k, v]) => (
            <li key={k} className="rounded-lg bg-stone-100 px-2 py-1">
              {FIELD_LABELS[k]?.[lang] ?? k}: {typeof v === "boolean" ? (v ? t.yes : t.no_) : String(v)}
            </li>
          ))}
        </ul>
      </div>
      {error != null && <p className="card text-rose-800" role="alert">{errorText(error, lang)}</p>}
      {!data && error == null && <p className="animate-pulse text-stone-500">{t.thinking}</p>}
      {data?.offline && (
        <p role="status" className="card border-amber-300 bg-amber-50 text-sm text-amber-900">
          {lang === "hi" ? "📴 ऑफ़लाइन नतीजा, आँकड़े आख़िरी बार अपडेट: " : "📴 Offline result, last updated "}
          {formatDate(data.offline.generated.slice(0, 10), lang)}
        </p>
      )}
      {data && <MoneyBanner money={data.money} />}
      {data && <TopPicks top={data.top} />}
      {data && <NextQuestion fu={data.follow_up} onAnswer={answer} />}
      {data && <JourneyLinks profile={profile} />}
      {data && <ConflictsPanel profile={profile} />}
      {data && (
        <div className="flex overflow-hidden rounded-xl border border-stone-300" role="tablist">
          {(["schemes", "documents"] as const).map((k) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
              className={`flex-1 px-3 py-2 font-medium ${tab === k ? "bg-emerald-700 text-white" : "bg-white text-stone-700"}`}>
              {k === "schemes" ? (lang === "hi" ? "योजनाएँ" : "Schemes") : (lang === "hi" ? "📄 दस्तावेज़" : "📄 Documents")}
            </button>
          ))}
        </div>
      )}
      {data && tab === "documents" && <DocumentsTab profile={profile} />}
      {data && tab === "schemes" && <DocumentReadiness schemes={data.schemes} />}
      {data && tab === "schemes" && ORDER.filter((v) => v !== "no").map((v) => {
        const open = v === "eligible" ? showEligible : showMaybe;
        const toggle = v === "eligible" ? () => setShowEligible(!showEligible) : () => setShowMaybe(!showMaybe);
        // the same scheme can be listed under several slugs: show each name once
        const seen = new Set<string>();
        const items = data.schemes.filter((s) => {
          const key = s.name.trim().toLowerCase();
          if (s.verdict !== v || seen.has(key)) return false;
          seen.add(key);
          return true;
        });
        if (!items.length) return null;
        const label = v === "eligible"
          ? (lang === "hi" ? `सभी ${items.length} पात्र योजनाएँ देखें` : `See all ${items.length} eligible schemes`)
          : (lang === "hi" ? `${items.length} योजनाएँ जिनके लिए और जानकारी चाहिए` : `${items.length} schemes that need more details`);
        return (
          <section key={v} className="space-y-2">
            <button type="button" data-testid={`${v}-toggle`} aria-expanded={open} onClick={toggle}
              className="btn-secondary w-full justify-between text-left">
              <span>{open ? "▾" : "▸"} {label}</span>
            </button>
            {open && <div data-testid={`${v}-list`} className="space-y-2">
            <h2 className="font-semibold">{t[v]} ({items.length})</h2>
            {items.slice(0, 20).map((s) => (
              <div key={s.slug} className="card hover:border-emerald-400">
                <Link href={`/scheme/${encodeURIComponent(s.slug)}`} className="block">
                <p className="font-medium">{s.name}
                  {s.benefit_amount && !s.closed ? <span className="ml-2"><Amount yearly={s.benefit_amount} monthly={s.benefit_monthly} /></span> : null}
                  {s.closes_on ? <span className={`ml-2 text-xs ${s.closed ? "text-rose-800" : "text-amber-800"}`}>{s.closed ? t.closedOn : t.closesOn} {formatDate(s.closes_on, lang)}</span> : null}
                </p>
                {s.reasons.length > 0 && <p className="text-sm text-stone-600">{s.reasons.join(" · ")}</p>}
                {s.missing.length > 0 && (
                  <p className="text-sm text-amber-800">{t.missingInfo}: {s.missing.map((m) => FIELD_LABELS[m]?.[lang] ?? m).join(", ")}</p>
                )}
                </Link>
                <WhyResult slug={s.slug} checks={s.checks} profile={profile} />
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-stone-500">
                  <VerificationBadge value={s.verification} /> {t.lastChecked}: {formatDate(s.last_checked, lang)}
                  <span className="ml-auto"><FeedbackButton slug={s.slug} name={s.name} verdict={s.verdict} profile={profile} /></span>
                </div>
              </div>
            ))}
            </div>}
          </section>
        );
      })}
      {data && tab === "schemes" && <WhyNot schemes={data.schemes} />}
      {data && <WhatIf profile={profile} base={data.schemes} />}
      {offlineReady && !data?.offline && (
        <p className="text-xs text-stone-500">
          📴 {lang === "hi" ? "बिना इंटरनेट के लिए सहेजा गया: इंटरनेट बंद करके भी यहाँ जानकारी बदलें, नतीजे फ़ोन पर ही मिलेंगे।"
            : "Saved for offline use: turn off the internet and change a detail; your phone will still give verdicts."}
        </p>
      )}
      <SaveAndQr profile={profile} />
      <AlertsOptIn profile={profile} />
      <Link href="/" className="btn-secondary">← {t.back}</Link>
    </div>
  );
}

export default function ResultPage() {
  return <Suspense fallback={null}><Result /></Suspense>;
}

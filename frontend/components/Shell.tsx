"use client";
// Header (language + text-size toggles), offline banner, footer with disclaimer and data credit.
import Link from "next/link";
import { StoryBar } from "@/components/StoryBar";
import { useEffect, useState, type ReactNode } from "react";
import { USE_MOCK } from "@/lib/api";
import { ANSWER_LANGS, ANSWER_LANG_NAMES, usePrefs } from "./Prefs";

export function Shell({ children }: { children: ReactNode }) {
  const { lang, setLang, large, setLarge, sahayak, setSahayak, answerLang, setAnswerLang, t } = usePrefs();
  const [online, setOnline] = useState(true);

  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    if ("serviceWorker" in navigator && process.env.NODE_ENV === "production") {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  return (
    <div className="mx-auto flex min-h-dvh max-w-2xl flex-col">
      <header className="no-print sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b border-stone-200 bg-white/95 px-3 py-2 backdrop-blur sm:px-4 sm:py-3">
        <Link href="/" className="flex items-center gap-2">
          <img src="/icons/icon.svg" alt="" width={32} height={32} className="rounded-lg" />
          <span className="brand-text leading-tight">
            <span className="block whitespace-nowrap text-lg font-bold text-emerald-800">Haqdar AI</span>
            <span className="tagline hidden whitespace-nowrap text-xs text-stone-500 sm:block">{t.tagline}</span>
          </span>
        </Link>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-1.5">
          <button
            type="button"
            onClick={() => setSahayak(!sahayak)}
            aria-pressed={sahayak}
            className={`btn-chip ${sahayak ? "bg-emerald-700 text-white" : ""}`}
            title={lang === "hi" ? "सहायक मोड: बड़े चित्र, बोलकर सवाल-जवाब" : "Sahayak mode: big pictures, spoken questions"}
          >
            🙋<span className="sr-only">Sahayak</span>
          </button>
          <button
            type="button"
            onClick={() => setLarge(!large)}
            aria-pressed={large}
            className={`btn-chip ${large ? "bg-emerald-700 text-white" : ""}`}
            title={t.largeText}
          >
            A<span className="text-lg">A</span>
          </button>
          <label className="flex items-center gap-1 text-xs text-stone-600" title={lang === "hi" ? "जवाब किस भाषा में चाहिए" : "Language for answers (12 languages)"}>
            <span aria-hidden>🗣</span>
            <span className="sr-only">{lang === "hi" ? "जवाब की भाषा" : "Answer language"}</span>
            <select value={answerLang} onChange={(e) => setAnswerLang(e.target.value as typeof answerLang)}
              className="max-w-[6.5rem] rounded-full border border-stone-300 bg-white px-2 py-1.5 text-sm"
              aria-label={lang === "hi" ? "जवाब की भाषा" : "Answer language"}>
              {(["auto", ...ANSWER_LANGS] as const).map((l) => (
                <option key={l} value={l}>{l === "auto" ? (lang === "hi" ? "अपने-आप" : "Auto") : ANSWER_LANG_NAMES[l]}</option>
              ))}
            </select>
          </label>
          <div className="flex overflow-hidden rounded-full border border-stone-300" role="group" aria-label="Language">
            {(["hi", "en"] as const).map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => setLang(l)}
                aria-pressed={lang === l}
                lang={l}
                className={`px-2.5 py-1.5 text-sm font-medium ${lang === l ? "bg-emerald-700 text-white" : "bg-white text-stone-700"}`}
              >
                {l === "hi" ? "हिंदी" : "English"}
              </button>
            ))}
          </div>
        </div>
      </header>

      {!online && <div role="status" className="bg-amber-100 px-4 py-2 text-sm text-amber-900">{t.offline}</div>}
      {USE_MOCK && <div className="bg-sky-50 px-4 py-1.5 text-xs text-sky-800">{t.mock}</div>}

      <nav data-testid="main-nav" className="no-print flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-stone-100 px-4 py-2 text-sm">
        <Link href="/browse" className="text-emerald-800 underline-offset-2 hover:underline">{t.navBrowse}</Link>
        <Link href="/check" className="text-emerald-800 underline-offset-2 hover:underline">{t.navCheck}</Link>
        <Link href="/applications" className="text-emerald-800 underline-offset-2 hover:underline">{lang === "hi" ? "मेरे आवेदन" : "My applications"}</Link>
        <Link href="/rejected" className="text-emerald-800 underline-offset-2 hover:underline">{lang === "hi" ? "अस्वीकृत?" : "Rejected?"}</Link>
        <Link href="/windows" className="text-emerald-800 underline-offset-2 hover:underline">{lang === "hi" ? "पोर्टल तारीख़ें" : "Portal dates"}</Link>
        <details className="relative" data-testid="nav-more-wrap">
          <summary data-testid="nav-more" className="cursor-pointer list-none text-emerald-800 underline-offset-2 hover:underline">
            {lang === "hi" ? "और ▾" : "More ▾"}
          </summary>
          <div data-testid="nav-menu" className="absolute right-0 z-20 mt-1 flex w-48 flex-col rounded-xl border border-stone-200 bg-white p-2 shadow-lg">
            <Link href="/family" className="rounded-lg px-2 py-2 text-emerald-800 hover:bg-emerald-50">{t.navFamily}</Link>
            <Link href="/helper" className="rounded-lg px-2 py-2 text-emerald-800 hover:bg-emerald-50">{t.navHelper}</Link>
            <Link href="/coverage" className="rounded-lg px-2 py-2 text-emerald-800 hover:bg-emerald-50">{t.navCoverage}</Link>
          </div>
        </details>
      </nav>

      <StoryBar />
      <main className="flex-1 px-4 py-4">{children}</main>

      <footer className="border-t border-stone-200 px-4 py-4 text-xs text-stone-500">
        <p>{t.disclaimer}</p>
        <p className="mt-1">{t.credit}</p>
        <p className="mt-1">🔒 {lang === "hi" ? "हम आपका नाम, फ़ोन या आधार कभी नहीं रखते।" : "We never store your name, phone number or Aadhaar."}{" "}
          <Link href="/impact" className="underline">{lang === "hi" ? "हम कैसे काम करते हैं" : "How we work"}</Link></p>
      </footer>
    </div>
  );
}

"use client";
// Result-page tools: what-if sliders, "why not" + nearest match, save on device + QR share.
import Link from "next/link";
import QRCode from "qrcode";
import { useEffect, useRef, useState } from "react";
import { eligibility } from "@/lib/api";
import { FIELD_LABELS } from "@/lib/i18n";
import { forgetProfile, loadProfile, saveProfile } from "@/lib/share";
import type { EligibilityItem, Lang, Profile } from "@/lib/types";
import { usePrefs } from "./Prefs";

/** Change income / age / land and see which schemes open up or drop (the rule engine is deterministic). */
export function WhatIf({ profile, base }: { profile: Profile; base: EligibilityItem[] }) {
  const { lang, t } = usePrefs();
  const [p, setP] = useState<Profile>(profile);
  const [diff, setDiff] = useState<{ up: string[]; down: string[] } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    if (JSON.stringify(p) === JSON.stringify(profile)) { setDiff(null); return; }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      eligibility(p, lang as Lang).then((r) => {
        const before = new Set(base.filter((s) => s.verdict === "eligible").map((s) => s.name));
        const after = new Set(r.schemes.filter((s) => s.verdict === "eligible").map((s) => s.name));
        setDiff({ up: [...after].filter((n) => !before.has(n)), down: [...before].filter((n) => !after.has(n)) });
      }).catch(() => setDiff(null));
    }, 400);
    return () => clearTimeout(timer.current);
  }, [p, profile, base, lang]);

  const slider = (field: "annual_income" | "age" | "land_acres", max: number, step: number, fallback: number) => (
    <label className="block text-sm">
      <span className="flex justify-between">
        <span>{FIELD_LABELS[field]?.[lang] ?? field}</span>
        <span className="tabular-nums font-medium">
          {field === "annual_income" ? "₹" : ""}{(p[field] ?? fallback).toLocaleString(lang === "hi" ? "hi-IN" : "en-IN")}
        </span>
      </span>
      <input type="range" min={0} max={max} step={step} value={p[field] ?? fallback}
        onChange={(e) => setP({ ...p, [field]: Number(e.target.value) })} className="w-full accent-emerald-700" />
    </label>
  );

  return (
    <details className="card">
      <summary className="cursor-pointer font-semibold">{t.whatIfTitle}</summary>
      <p className="mt-1 text-sm text-stone-600">{t.whatIfHelp}</p>
      <div className="mt-3 space-y-3">
        {slider("annual_income", 1000000, 10000, 100000)}
        {slider("age", 100, 1, 30)}
        {slider("land_acres", 20, 0.5, 0)}
      </div>
      {diff && (
        <div className="mt-3 space-y-1 text-sm">
          {diff.up.length > 0 && <p className="text-emerald-800">+ {diff.up.length} {t.unlocked}: {diff.up.slice(0, 5).join(" · ")}</p>}
          {diff.down.length > 0 && <p className="text-rose-800">− {diff.down.length} {t.dropped}: {diff.down.slice(0, 5).join(" · ")}</p>}
          {!diff.up.length && !diff.down.length && <p className="text-stone-500">=</p>}
        </div>
      )}
      <button type="button" onClick={() => setP(profile)} className="btn-chip mt-3">{t.reset}</button>
    </details>
  );
}

/** Ruled-out schemes with the rule that failed, and the closest scheme in the same category that fits. */
export function WhyNot({ schemes }: { schemes: EligibilityItem[] }) {
  const { t } = usePrefs();
  const seen = new Set<string>();
  const no = schemes.filter((s) => {
    const k = s.name.toLowerCase();
    if (s.verdict !== "no" || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
  if (!no.length) return null;
  return (
    <details className="card">
      <summary className="cursor-pointer font-semibold">{t.whyNotTitle} ({no.length})</summary>
      <ul className="mt-3 space-y-2 text-sm">
        {no.slice(0, 25).map((s) => (
          <li key={s.slug} className="border-t border-stone-100 pt-2">
            <Link href={`/scheme/${encodeURIComponent(s.slug)}`} className="font-medium underline">{s.name}</Link>
            {s.reasons.length > 0 && <p className="text-stone-600">✕ {s.reasons.join(" · ")}</p>}
            {s.nearest && (
              <p className="text-emerald-800">
                → {t.tryInstead}: <Link href={`/scheme/${encodeURIComponent(s.nearest.slug)}`} className="underline">{s.nearest.name}</Link>
                {" "}({t[s.nearest.verdict]})
              </p>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Keep the profile on this phone (no login) and show a QR code of the share link. */
export function SaveAndQr({ profile }: { profile: Profile }) {
  const { t } = usePrefs();
  const [saved, setSaved] = useState(false);
  const [qr, setQr] = useState<string | null>(null);
  useEffect(() => {
    setSaved(JSON.stringify(loadProfile()) === JSON.stringify(profile));
  }, [profile]);

  async function showQr() {
    setQr(qr ? null : await QRCode.toDataURL(window.location.href, { margin: 1, width: 240 }));
  }

  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        {saved ? (
          <button type="button" className="btn-chip" onClick={() => { forgetProfile(); setSaved(false); }}>
            ✓ {t.saved} · {t.forget}
          </button>
        ) : (
          <button type="button" className="btn-chip" onClick={() => { saveProfile(profile); setSaved(true); }}>{t.saveProfile}</button>
        )}
        <button type="button" className="btn-chip" onClick={showQr}>{t.showQr}</button>
      </div>
      {qr && (
        <div>
          <img src={qr} alt="QR code" width={240} height={240} className="rounded-lg border border-stone-200" />
          <p className="mt-1 text-xs text-stone-500">{t.qrHelp}</p>
        </div>
      )}
    </div>
  );
}

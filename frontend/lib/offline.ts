// Offline eligibility (F25): keep the /criteria/export bundle in the Cache API (the service worker refreshes it too)
// and answer the eligibility form and the scheme checker with the TypeScript port of the rule engine when there's no
// network. Results say "offline result, last updated <date>". Kill switch: NEXT_PUBLIC_OFFLINE_ENGINE=0.
import { API_URL } from "./api";
import { evaluate, moneyTotal, type Bundle, type BundleScheme } from "./engine";
import type { CheckResult, EligibilityResponse, Lang, Profile, Verdict } from "./types";

export const OFFLINE_CACHE = "haqdar-offline-v1";
const META_KEY = "haqdar.offline.meta";
const BUNDLE_VERSION = 3;   // backend/features/offline.py VERSION
export const OFFLINE_ON = process.env.NEXT_PUBLIC_OFFLINE_ENGINE !== "0";

export const bundleUrl = (state?: string | null) => `${API_URL}/criteria/export?state=${encodeURIComponent(state || "")}`;

interface Meta { state: string | null; generated: string; url: string }

/** Download (or refresh) the bundle for this state while online. Cheap: the API and browser cache it for a day. */
export async function primeOffline(state?: string | null): Promise<void> {
  if (!OFFLINE_ON || !API_URL || typeof caches === "undefined") return;
  try {
    const url = bundleUrl(state);
    const res = await fetch(url);
    if (!res.ok) return;
    const copy = res.clone();
    const b = (await res.json()) as Bundle;
    await (await caches.open(OFFLINE_CACHE)).put(url, copy);
    localStorage.setItem(META_KEY, JSON.stringify({ state: b.state, generated: b.generated, url } satisfies Meta));
  } catch { /* offline or storage blocked: try again next time */ }
}

async function loadBundle(state?: string | null): Promise<Bundle | null> {
  if (!OFFLINE_ON || typeof caches === "undefined") return null;
  try {
    const cache = await caches.open(OFFLINE_CACHE);
    let hit = await cache.match(bundleUrl(state));
    if (!hit) {
      const meta = JSON.parse(localStorage.getItem(META_KEY) || "null") as Meta | null;
      if (meta) hit = await cache.match(meta.url);           // another state's bundle still has every central scheme
    }
    if (!hit) return null;
    const b = (await hit.json()) as Bundle;
    // older bundles lack the special conditions (v2) or the "any one of" groups (v3): their verdicts would be wrong
    return b.version >= BUNDLE_VERSION ? b : null;
  } catch {
    return null;
  }
}

export function offlineMeta(): Meta | null {
  try { return JSON.parse(localStorage.getItem(META_KEY) || "null"); } catch { return null; }
}

export async function offlineEligibility(profile: Profile, lang: Lang): Promise<EligibilityResponse | null> {
  const b = await loadBundle(profile.state);
  if (!b) return null;
  const engineLang = lang === "hi" || lang === "hinglish" ? lang : "en";
  const verdicts = evaluate(profile as Record<string, string | number | boolean>, b.schemes, b, engineLang);
  const bySlug: Record<string, BundleScheme> = Object.fromEntries(b.schemes.map((s) => [s.slug, s]));
  const counts = { eligible: 0, maybe: 0, no: 0 } as Record<Verdict, number>;
  for (const v of verdicts) counts[v.verdict] += 1;
  const m = moneyTotal(verdicts, bySlug);
  return {
    profile, counts, follow_up: null,
    money: { ...m },
    schemes: verdicts.slice(0, 300).map((v) => {
      const s = bySlug[v.slug];
      return { slug: v.slug, name: v.name, verdict: v.verdict, reasons: v.reasons, missing: v.missing, also_check: v.also_check,
        source_url: s.source_url ?? null, last_checked: null, verification: (s.verification ?? null) as never,
        benefit_amount: s.benefit_amount ?? null, state: s.state ?? null, category: s.category ?? null,
        closes_on: s.closes_on ?? null, closed: s.closed ?? null };
    }),
    offline: { generated: b.generated },
  };
}

const FLAG_RE: [RegExp, string, string][] = [
  [/\botp\b|ओटीपी/i, "asks for an OTP: never share it", "ओटीपी माँगता है: कभी न बताएँ"],
  [/upi\s*pin|\bpin\b|पिन/i, "asks for a PIN: you only enter a PIN to pay", "पिन माँगता है: पिन सिर्फ़ पैसे भेजने के लिए डलता है"],
  [/fee|शुल्क|फीस|₹\s*\d+\s*(jama|जमा)/i, "asks for a fee: applying is free", "शुल्क माँगता है: आवेदन मुफ़्त है"],
  [/bit\.ly|tinyurl|cutt\.ly|t\.co\//i, "has a short link: don't click", "छोटा लिंक है: क्लिक न करें"],
  [/aaj hi|आज ही|last date today|limited seats|सीमित/i, "pushes you to hurry", "जल्दी करने का दबाव"],
];

/** A smaller /check when offline: does the name match a scheme in the bundle + the most common red flags. */
export async function offlineCheck(text: string, lang: "en" | "hi"): Promise<CheckResult | null> {
  const b = await loadBundle(offlineMeta()?.state);
  if (!b) return null;
  const words = new Set((text.toLowerCase().match(/[a-z\u0900-\u097f]{3,}/g) || [])
    .filter((w) => !["yojana", "scheme", "pradhan", "mantri", "the", "and", "for", "योजना"].includes(w)));
  const scored = b.schemes.map((s) => {
    const nw = s.name.toLowerCase().match(/[a-z\u0900-\u097f]{3,}/g) || [];
    const hit = nw.filter((w) => words.has(w)).length;
    return { s, share: nw.length ? hit / nw.length : 0 };
  }).filter((x) => x.share > 0).sort((a, b2) => b2.share - a.share).slice(0, 3);
  const flags = FLAG_RE.filter(([re]) => re.test(text)).map(([, en, hi]) => (lang === "hi" ? hi : en));
  const verdict = scored[0]?.share >= 0.6 ? "official" : scored.length ? "similar" : "not_found";
  const level = flags.length && verdict !== "official" ? "red" : verdict === "official" && !flags.length ? "green" : flags.length ? "red" : "yellow";
  const when = new Date(b.generated).toLocaleDateString(lang === "hi" ? "hi-IN" : "en-IN");
  return {
    verdict, named: null, red_flags: flags, level,
    matches: verdict === "not_found" ? [] : scored.map(({ s, share }) => ({ slug: s.slug, name: s.name, state: s.state ?? null, source_url: s.source_url ?? null, match: Math.round(share * 100) / 100 })),
    advice: lang === "hi" ? `ऑफ़लाइन जाँच (आँकड़े ${when} तक के)। इंटरनेट आने पर दोबारा जाँचें।` : `Offline check (data as of ${when}). Check again when you're online.`,
  };
}

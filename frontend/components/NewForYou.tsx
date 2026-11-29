"use client";
// "New for you": with saved details, compare today's eligible schemes with the ones seen last time.
// Runs on the device only; the seen list is kept in localStorage.
import { useEffect, useState } from "react";
import { eligibility } from "@/lib/api";
import { encodeProfile, loadProfile } from "@/lib/share";
import type { Lang } from "@/lib/types";
import { usePrefs } from "./Prefs";

const SEEN_KEY = "haqdar.seenEligible";

export function NewForYou() {
  const { lang, t } = usePrefs();
  const [fresh, setFresh] = useState<{ n: number; href: string } | null>(null);

  useEffect(() => {
    const p = loadProfile();
    if (!p || !Object.keys(p).length) return;
    eligibility(p, lang as Lang).then((r) => {
      const now = r.schemes.filter((s) => s.verdict === "eligible" && !s.closed).map((s) => s.slug);
      let seen: string[] | null = null;
      try { seen = JSON.parse(localStorage.getItem(SEEN_KEY) || "null"); } catch { seen = null; }
      if (seen === null) {   // first visit: remember, don't announce everything as "new"
        localStorage.setItem(SEEN_KEY, JSON.stringify(now));
        return;
      }
      const added = now.filter((s) => !seen!.includes(s));
      if (added.length) setFresh({ n: added.length, href: `/result?p=${encodeProfile(p)}&l=${lang}` });
    }).catch(() => undefined);
  }, [lang]);

  if (!fresh) return null;
  return (
    <a href={fresh.href} className="card block border-emerald-300 bg-emerald-50"
      onClick={() => {
        const p = loadProfile();
        if (p) eligibility(p, lang as Lang).then((r) => localStorage.setItem(SEEN_KEY,
          JSON.stringify(r.schemes.filter((s) => s.verdict === "eligible").map((s) => s.slug)))).catch(() => undefined);
      }}>
      ★ {t.newForYou.replace("{n}", String(fresh.n))} — <span className="underline">{t.seeThem}</span>
    </a>
  );
}

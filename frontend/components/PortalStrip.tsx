"use client";
// Home strip (F22): "🟢 Open now: UP Scholarship correction window, closes 15 Jan" for the saved state (or central).
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePrefs } from "@/components/Prefs";
import { portalWindows, type PortalWindow } from "@/lib/rights";
import { loadProfile } from "@/lib/share";

export function PortalStrip() {
  const { lang } = usePrefs();
  const [rows, setRows] = useState<PortalWindow[]>([]);
  useEffect(() => {
    const state = loadProfile()?.state ?? null;
    let live = true;               // drop a reply in the previous language
    portalWindows(state, lang)
      .then((r) => { if (live) setRows(r.windows.filter((w) => w.status === "open" || w.status === "opens_soon").slice(0, 3)); })
      .catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [lang]);
  if (!rows.length) return null;
  return (
    <section className="card space-y-1 border-emerald-300 bg-emerald-50">
      {rows.map((w) => (
        <a key={w.key} href={w.source_url} target="_blank" rel="noopener noreferrer" className="block text-sm font-medium text-emerald-950 hover:underline">
          {w.message}{w.closing_soon ? " ⏰" : ""} ↗
        </a>
      ))}
      <Link href="/windows" className="text-xs text-emerald-800 underline">{lang === "hi" ? "सभी पोर्टल विंडो देखें" : "All portal windows"} →</Link>
    </section>
  );
}

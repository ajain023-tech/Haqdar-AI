// /scheme/[slug]: server-rendered title + description (search engines, link previews), client view below.
import type { Metadata } from "next";
import { SchemeView } from "@/components/SchemeView";

const API = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

async function fetchScheme(slug: string): Promise<{ name: string; benefits?: string | null; state?: string } | null> {
  if (!API) return null;
  try {
    const r = await fetch(`${API}/schemes/${encodeURIComponent(slug)}`, { next: { revalidate: 86400 } });
    return r.ok ? r.json() : null;
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const s = await fetchScheme(slug);
  if (!s) return { title: "Scheme — Haqdar AI" };
  const where = s.state && s.state !== "ALL" ? ` (${s.state})` : "";
  const desc = (s.benefits || "").replace(/\s+/g, " ").slice(0, 155) ||
    `Eligibility, benefits, documents and how to apply for ${s.name}.`;
  return {
    title: `${s.name}${where}: eligibility, benefits, documents — Haqdar AI`,
    description: desc,
    alternates: { canonical: `/scheme/${slug}` },
    openGraph: { title: s.name, description: desc, type: "article" },
  };
}

export default function SchemePage() {
  return <SchemeView />;
}

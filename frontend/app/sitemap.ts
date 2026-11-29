// sitemap.xml: the app's pages + one URL per scheme (from the API), refreshed daily.
import type { MetadataRoute } from "next";

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "https://haqdar-ai-two.vercel.app").replace(/\/$/, "");
const API = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");
export const revalidate = 86400;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const pages: MetadataRoute.Sitemap = ["", "/browse", "/check", "/coverage", "/family", "/helper"].map((p) => ({
    url: `${SITE}${p}`, changeFrequency: "weekly", priority: p ? 0.6 : 1,
  }));
  if (!API) return pages;
  try {
    const r = await fetch(`${API}/schemes`, { next: { revalidate } });
    const { schemes } = (await r.json()) as { schemes: { slug: string; updated_at?: string }[] };
    return pages.concat(schemes.map((s) => ({
      url: `${SITE}/scheme/${encodeURIComponent(s.slug)}`,
      lastModified: s.updated_at ? new Date(s.updated_at) : undefined,
      changeFrequency: "weekly" as const, priority: 0.8,
    })));
  } catch {
    return pages;
  }
}

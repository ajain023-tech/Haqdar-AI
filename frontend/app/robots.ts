import type { MetadataRoute } from "next";

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "https://haqdar-ai-two.vercel.app").replace(/\/$/, "");

export default function robots(): MetadataRoute.Robots {
  // Result links carry a profile in the URL: keep them out of search indexes.
  return { rules: [{ userAgent: "*", allow: "/", disallow: ["/result"] }], sitemap: `${SITE}/sitemap.xml` };
}

// Helper-mode CSV: header row + comma-separated values -> profiles. Unknown columns (e.g. a name) are dropped.
import type { Profile } from "./types";

const NUMERIC = new Set(["age", "annual_income", "land_acres"]);
const BOOLEAN = new Set(["bpl", "disability", "minority"]);
const ALLOWED = new Set(["ref", "state", "age", "gender", "occupation", "annual_income", "land_acres",
  "social_category", "disability", "bpl", "marital_status", "residence", "minority"]);

/** Minimal CSV: header row, comma-separated, optional double quotes. Unknown columns (e.g. name) are dropped. */
export function parseCsv(text: string): (Profile & { ref?: string })[] {
  const rows = text.trim().split(/\r?\n/).filter((l) => l.trim());
  if (rows.length < 2) return [];
  const split = (l: string) => (l.match(/("([^"]|"")*"|[^,]*)(,|$)/g) || [])
    .map((c) => c.replace(/,$/, "").replace(/^"|"$/g, "").replace(/""/g, '"').trim()).slice(0, -1);
  const head = split(rows[0]).map((h) => h.toLowerCase().replace(/\s+/g, "_"));
  return rows.slice(1, 101).map((line) => {
    const cells = split(line);
    const p: Record<string, unknown> = {};
    head.forEach((h, i) => {
      const v = cells[i];
      if (!ALLOWED.has(h) || v === undefined || v === "") return;
      if (NUMERIC.has(h)) { const n = Number(v.replace(/,/g, "")); if (!Number.isNaN(n)) p[h] = n; }
      else if (BOOLEAN.has(h)) p[h] = /^(y|yes|true|1|haan|हाँ)$/i.test(v);
      else p[h] = v;
    });
    return p as Profile & { ref?: string };
  });
}

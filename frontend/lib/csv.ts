// Helper-mode CSV: header row + comma-separated values -> profiles. Unknown columns (e.g. a name) are dropped.
import { PROFILE_FIELDS } from "./share";
import type { Profile } from "./types";

const NUMERIC = new Set(["age", "annual_income", "land_acres", "children", "girl_children"]);
const BOOLEAN = new Set(["bpl", "disability", "minority", "pregnant", "ex_serviceman", "labour_card", "family_death",
  "marriage_planned"]);
const ALLOWED = new Set<string>(["ref", "group", ...PROFILE_FIELDS, "applied", "documents"]);
const LIST = new Set(["applied", "documents"]);   // semicolon-separated: scheme slugs / names, documents the person has

/** Minimal CSV: header row, comma-separated, optional double quotes. Unknown columns (e.g. name) are dropped. */
export type CsvRow = Profile & { ref?: string; group?: string; applied?: string[]; documents?: string[] };
export function parseCsv(text: string): CsvRow[] {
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
      if (LIST.has(h)) p[h] = v.split(";").map((x) => x.trim()).filter(Boolean);
      else if (NUMERIC.has(h)) { const n = Number(v.replace(/,/g, "")); if (!Number.isNaN(n)) p[h] = n; }
      else if (BOOLEAN.has(h)) p[h] = /^(y|yes|true|1|haan|हाँ)$/i.test(v);
      else p[h] = v;
    });
    return p as CsvRow;
  });
}

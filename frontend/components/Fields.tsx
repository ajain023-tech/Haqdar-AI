"use client";
// Small labelled inputs for profile fields (family page, helper mode). Empty = "not stated".
import type { ReactNode } from "react";
import { FIELD_LABELS } from "@/lib/i18n";
import { OCCUPATIONS, STATES } from "@/lib/states";
import type { Profile } from "@/lib/types";
import { usePrefs } from "./Prefs";

type Setter = (p: Profile) => void;

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block text-stone-600">{label}</span>
      {children}
    </label>
  );
}

const box = "w-full rounded-lg border border-stone-300 px-2 py-2";

export function Field({ name, p, set }: { name: keyof Profile; p: Profile; set: Setter }) {
  const { lang, t } = usePrefs();
  const label = FIELD_LABELS[name]?.[lang] ?? name;
  const v = p[name];
  const put = (val: unknown) => set({ ...p, [name]: val === "" || val === undefined ? undefined : val });
  const yesNo = (
    <select className={box} value={v === undefined ? "" : v ? "yes" : "no"}
      onChange={(e) => put(e.target.value === "" ? undefined : e.target.value === "yes")}>
      <option value="">—</option><option value="yes">{t.yes}</option><option value="no">{t.no_}</option>
    </select>
  );
  const choose = (opts: string[]) => (
    <select className={box} value={(v as string) ?? ""} onChange={(e) => put(e.target.value)}>
      <option value="">—</option>
      {opts.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
    </select>
  );
  let input: ReactNode;
  switch (name) {
    case "state": input = choose(STATES); break;
    case "gender": input = choose(["female", "male", "other"]); break;
    case "occupation": input = choose(OCCUPATIONS); break;
    case "social_category": input = choose(["General", "OBC", "SC", "ST", "EWS"]); break;
    case "marital_status": input = choose(["never_married", "married", "widowed", "divorced", "separated"]); break;
    case "residence": input = choose(["rural", "urban"]); break;
    case "bpl": case "disability": case "minority": input = yesNo; break;
    default:
      input = (
        <input type="number" min={0} inputMode="numeric" className={box} value={(v as number | undefined) ?? ""}
          onChange={(e) => put(e.target.value === "" ? undefined : Number(e.target.value))} />
      );
  }
  return <Row label={label}>{input}</Row>;
}

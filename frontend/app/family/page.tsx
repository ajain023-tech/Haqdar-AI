"use client";
// Family view: shared household facts + each member -> schemes per person and a family total.
import { useState } from "react";
import { Field } from "@/components/Fields";
import { MemberResultCard } from "@/components/MemberResultCard";
import { usePrefs } from "@/components/Prefs";
import { household } from "@/lib/api";
import { inr } from "@/lib/i18n";
import { loadProfile } from "@/lib/share";
import type { HouseholdResult, Lang, Profile } from "@/lib/types";

type Member = Profile & { label?: string };
const SHARED: (keyof Profile)[] = ["state", "annual_income", "bpl", "residence", "social_category", "minority", "land_acres"];
const OWN: (keyof Profile)[] = ["age", "gender", "occupation", "marital_status", "disability"];

export default function FamilyPage() {
  const { lang, t } = usePrefs();
  const saved = typeof window !== "undefined" ? loadProfile() : null;
  const [shared, setShared] = useState<Profile>(() =>
    Object.fromEntries(Object.entries(saved || {}).filter(([k]) => (SHARED as string[]).includes(k))) as Profile);
  const [members, setMembers] = useState<Member[]>([{ label: "" }, { label: "" }]);
  const [res, setRes] = useState<HouseholdResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function run() {
    setBusy(true);
    setError(false);
    try {
      setRes(await household(shared, members, lang as Lang));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">{t.familyTitle}</h1>
      <p className="text-sm text-stone-600">{t.familyHelp}</p>

      <section className="card space-y-3">
        <h2 className="font-semibold">{t.familyShared}</h2>
        <div className="grid grid-cols-2 gap-3">
          {SHARED.map((f) => <Field key={f} name={f} p={shared} set={setShared} />)}
        </div>
      </section>

      {members.map((m, i) => (
        <section key={i} className="card space-y-3">
          <div className="flex items-end gap-2">
            <label className="block flex-1 text-sm">
              <span className="mb-1 block text-stone-600">{t.memberLabel}</span>
              <input className="w-full rounded-lg border border-stone-300 px-2 py-2" maxLength={40} value={m.label || ""}
                onChange={(e) => setMembers(members.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
            </label>
            {members.length > 1 && (
              <button type="button" className="btn-chip" onClick={() => setMembers(members.filter((_, j) => j !== i))}>
                {t.removeMember}
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            {OWN.map((f) => (
              <Field key={f} name={f} p={m}
                set={(p) => setMembers(members.map((x, j) => (j === i ? { ...p, label: x.label } : x)))} />
            ))}
          </div>
        </section>
      ))}

      <div className="flex gap-2">
        {members.length < 10 && (
          <button type="button" className="btn-secondary flex-1" onClick={() => setMembers([...members, { label: "" }])}>
            {t.addMember}
          </button>
        )}
        <button type="button" className="btn-primary flex-1" disabled={busy} onClick={run}>
          {busy ? t.thinking : t.checkFamily}
        </button>
      </div>

      {error && <p className="card text-rose-800">{t.errNetwork}</p>}
      {res && (
        <>
          {res.money.eligible_total > 0 && (
            <p className="card border-emerald-300 bg-emerald-50 text-lg">
              {t.familyTotal} <span className="text-2xl font-bold text-emerald-800">{inr(res.money.eligible_total, lang)}</span>
              <span className="block text-xs text-stone-500">{t.moneyNote}</span>
            </p>
          )}
          {res.members.map((m, i) => (
            <MemberResultCard key={i} m={m} title={m.label || `${t.person} ${i + 1}`} />
          ))}
        </>
      )}
    </div>
  );
}

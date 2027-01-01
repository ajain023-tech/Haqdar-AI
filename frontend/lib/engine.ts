// Offline rule engine (F25): a line-by-line port of backend/rules/engine.py's evaluate_one / evaluate, so the
// eligibility form still gives verdicts with no network. State aliases and occupation / marital implications come
// from the /criteria/export bundle (one source of truth: backend/core/states.py + backend/rules/engine.py).
// Parity with Python is checked on shared fixtures: `npm run test:engine` (frontend/tests/engine_parity.mjs).
// Keep this file to erasable TypeScript only (no enums / namespaces / parameter properties): Node runs it directly.

export type EVerdict = "eligible" | "maybe" | "no";

export interface Range { min?: number | null; max?: number | null }
export interface Criteria {
  states?: string[] | null;
  age?: Range | null;
  gender?: string | null;
  occupation?: string[] | null;
  land_acres?: Range | null;
  annual_income?: Range | null;
  social_category?: string[] | null;
  disability?: boolean | null;
  bpl?: boolean | null;
  marital_status?: string[] | null;
  residence?: string | null;
  minority?: boolean | null;
  _extracted_by?: string | null;
  _not_expressible?: string[] | null;
  _requires?: Requirement[] | null;   // special conditions, precomputed by backend/rules/special.py
  _open?: string[] | null;            // official conditions still unchecked (shown as "also check")
}
export interface Requirement {
  key: string;
  op: "any_of" | "true" | "min" | "max" | "min_level" | "never" | "confirm" | "either";
  options?: Requirement[];
  field?: string;
  values?: string[];
  value?: number | string;
  soft?: boolean;                     // inferred "any one of" group: met gives "maybe", not "eligible"
}
export interface BundleScheme {
  id: number;
  slug: string;
  name: string;
  state?: string | null;
  category?: string | null;
  verification?: string | null;
  criteria: Criteria;
  benefit_amount?: number | null;
  amount?: number;
  source_url?: string | null;
  closes_on?: string;
  closed?: boolean;
  pension_group?: string | null;
}
export interface Tables {
  aliases: Record<string, string>;
  short_codes: Record<string, string>;
  occupation_implies: Record<string, string[]>;
  marital_implies: Record<string, string[]>;
  education_levels?: string[];
  req_labels?: Record<string, Record<string, string>>;
}
export interface Bundle extends Tables { version: number; generated: string; state: string | null; schemes: BundleScheme[] }
export interface EngineVerdict {
  scheme_id: number;
  slug: string;
  name: string;
  verdict: EVerdict;
  reasons: string[];
  missing: string[];
  also_check: string[];
}
export type EProfile = Record<string, string | number | boolean | null | undefined>;

const ORDER: Record<EVerdict, number> = { eligible: 0, maybe: 1, no: 2 };

const T: Record<string, Record<string, string>> = {
  en: {
    state_only: "only for residents of {v}", state_ok: "you live in {v}",
    below_min: "{label} {v} is below the minimum {lim}", above_max: "{label} {v} is above the maximum {lim}",
    within: "{label} {v} is within the limit", gender_only: "only for {v} applicants",
    gender_ok: "{v} applicant", one_of: "{label} must be {v}", is: "{label}: {v}",
    flag_only: "only for {v}", flag_ok: "{v}", no_rules: "eligibility rules not extracted yet; check the official page",
    general_only: "only general conditions (age / state) could be checked; read the official rules",
    age: "Age", annual_income: "Family income ₹", land_acres: "Land (acres)", occupation: "occupation",
    social_category: "category", disability: "persons with disability", bpl: "BPL households",
    female: "female", male: "male",
    marital_status: "marital status", residence: "area", minority: "religious minorities",
    never_married: "unmarried", married: "married", widowed: "widowed", divorced: "divorced",
    separated: "separated", rural: "rural", urban: "urban",
  },
  hi: {
    state_only: "सिर्फ़ {v} के निवासियों के लिए", state_ok: "आप {v} में रहते हैं",
    below_min: "{label} {v} न्यूनतम सीमा {lim} से कम है", above_max: "{label} {v} अधिकतम सीमा {lim} से ज़्यादा है",
    within: "{label} {v} सीमा के अंदर है", gender_only: "सिर्फ़ {v} आवेदकों के लिए",
    gender_ok: "{v} आवेदक", one_of: "{label} {v} होना चाहिए", is: "{label}: {v}",
    flag_only: "सिर्फ़ {v} के लिए", flag_ok: "{v}", no_rules: "पात्रता नियम अभी दर्ज नहीं हैं; आधिकारिक पेज देखें",
    general_only: "सिर्फ़ सामान्य शर्तें (उम्र / राज्य) जाँची जा सकीं; आधिकारिक नियम पढ़ें",
    age: "उम्र", annual_income: "पारिवारिक आय ₹", land_acres: "ज़मीन (एकड़)", occupation: "पेशा",
    social_category: "वर्ग", disability: "दिव्यांग व्यक्तियों", bpl: "बीपीएल परिवारों",
    female: "महिला", male: "पुरुष",
    marital_status: "वैवाहिक स्थिति", residence: "क्षेत्र", minority: "अल्पसंख्यकों",
    never_married: "अविवाहित", married: "विवाहित", widowed: "विधवा/विधुर", divorced: "तलाकशुदा",
    separated: "अलग रह रहे", rural: "ग्रामीण", urban: "शहरी",
  },
  hinglish: {
    state_only: "sirf {v} ke residents ke liye", state_ok: "aap {v} mein rehte hain",
    below_min: "{label} {v} minimum {lim} se kam hai", above_max: "{label} {v} maximum {lim} se zyada hai",
    within: "{label} {v} limit ke andar hai", gender_only: "sirf {v} applicants ke liye",
    gender_ok: "{v} applicant", one_of: "{label} {v} hona chahiye", is: "{label}: {v}",
    flag_only: "sirf {v} ke liye", flag_ok: "{v}", no_rules: "eligibility rules abhi extract nahi hue; official page dekhein",
    general_only: "sirf general shartein (umar / state) check ho payin; official rules padhein",
    age: "Umar", annual_income: "Family income ₹", land_acres: "Zameen (acre)", occupation: "kaam",
    social_category: "category", disability: "divyang logon", bpl: "BPL parivaron",
    female: "mahila", male: "purush",
    marital_status: "marital status", residence: "area", minority: "minority community",
    never_married: "unmarried", married: "shaadishuda", widowed: "vidhwa/vidhur", divorced: "talaakshuda",
    separated: "alag", rural: "gaon", urban: "shehar",
  },
};

function fmt(template: string, vars: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, k: string) => vars[k] ?? `{${k}}`);
}

/** Python's _fmt: integers plain (with thousands commas from 10,000), others like "{:g}". */
export function fmtNum(n: number): string {
  if (Number.isInteger(n)) return n >= 10000 ? n.toLocaleString("en-US") : String(n);
  const exp = Math.floor(Math.log10(Math.abs(n)));
  if (exp < -4 || exp >= 6) {                                   // "{:g}" switches to 1.23457e+06
    const [m, e] = n.toExponential(5).split("e");
    const mant = m.includes(".") ? m.replace(/0+$/, "").replace(/\.$/, "") : m;
    const ev = Number(e);
    return `${mant}e${ev < 0 ? "-" : "+"}${String(Math.abs(ev)).padStart(2, "0")}`;
  }
  // 6 significant digits, exact halves to even (Python's formatting), e.g. 100000.5 -> "100000"
  // toPrecision rounds the exact binary value half-up; only a true tie (…5000… exactly) needs fixing.
  const exact = Math.abs(n).toPrecision(100).replace(/e.*$/, "");
  const sig = exact.replace(".", "").replace(/^0+/, "");
  const rest = sig.slice(6);
  if (rest[0] === "5" && /^0*$/.test(rest.slice(1)) && Number(sig[5]) % 2 === 0) {
    const scale = 10 ** (5 - exp);
    return String((Math.sign(n) * Math.trunc(Math.abs(n) * scale)) / scale);   // round down to the even digit
  }
  return String(Number(n.toPrecision(6)));
}

function normKey(s: string): string {
  return s.normalize("NFC").replace(/\s*&\s*/g, " and ").replace(/\s+/g, " ").trim().toLowerCase();
}

/** backend/core/states.py normalise_state: canonical spelling when known, else the value unchanged. */
export function normaliseState(value: unknown, t: Tables): string | null {
  if (!value || typeof value !== "string") return (value as string | null) ?? null;
  const key = normKey(value);
  return t.aliases[key] ?? t.short_codes[key.toUpperCase()] ?? value;
}

function occupations(value: unknown, t: Tables): Set<string> {
  const vals = new Set<string>(typeof value === "string" ? [value] : ((value as string[]) || []));
  for (const v of [...vals]) for (const x of t.occupation_implies[v] || []) vals.add(x);
  return vals;
}

function humanCriteria(s: BundleScheme): boolean {
  return s.verification === "verified" || (s.criteria || {})._extracted_by === "manual-draft";
}

const has = (v: unknown) => v !== null && v !== undefined && v !== "" && v !== false && v !== 0;
const isSet = (v: unknown) => v !== null && v !== undefined;

function reqLabel(req: Requirement, t: Tables, lang: string): string {
  const labels = (t.req_labels || {})[req.key] || {};
  const lab = labels[lang] || labels.en || req.key;
  return lab.replace("{v}", (req.values || []).join(", "));
}

/** backend/rules/engine.py _check_requirement: true = met, false = not met, null = the profile doesn't say. */
function checkRequirement(req: Requirement, profile: EProfile, t: Tables): boolean | null {
  if (req.op === "never") return false;
  if (req.op === "confirm") return null;
  if (req.op === "either") {                 // met if any option is met; unknown if none met but one is unknown
    const results = (req.options || []).map((o) => checkRequirement(o, profile, t));
    return results.includes(true) ? true : results.includes(null) ? null : false;
  }
  const fld = req.field || "";
  let val = fld ? profile[fld] : undefined;
  if (req.op === "any_of") {
    if (!val) return null;
    if (fld === "state") {
      const want = new Set((req.values || []).map((x) => normaliseState(x, t)));
      return want.has(normaliseState(val, t));
    }
    if (fld !== "occupation") return (req.values || []).includes(String(val));
    const mine = occupations(val, t);
    return (req.values || []).some((x) => mine.has(x));
  }
  if (req.op === "true") return isSet(val) ? Boolean(val) : null;
  if (req.op === "min") {
    if (fld === "girl_children" && profile.gender === "female" && isSet(profile.age) && Number(profile.age) < 18) return true;
    if (!isSet(val) && fld === "children" && profile.girl_children) val = profile.girl_children;
    return isSet(val) ? Number(val) >= Number(req.value) : null;
  }
  if (req.op === "max") return isSet(val) ? Number(val) <= Number(req.value) : null;
  if (req.op === "min_level") {
    if (!val) return null;
    const levels = t.education_levels || [];
    return levels.indexOf(String(val)) >= levels.indexOf(String(req.value));
  }
  return null;
}

export function evaluateOne(profile: EProfile, scheme: BundleScheme, t: Tables, lang = "en"): EngineVerdict {
  const tx = T[lang] || T.en;
  const c: Criteria = scheme.criteria || {};
  const v: EngineVerdict = { scheme_id: scheme.id, slug: scheme.slug, name: scheme.name, verdict: "eligible",
    reasons: [], missing: [], also_check: [...(c._open ?? c._not_expressible ?? [])] };
  const fails: string[] = [];
  const ok: string[] = [];
  let general = 0;

  const states = (c.states && c.states.length ? c.states : ["ALL"]).map((x) => normaliseState(x, t) as string);
  if (!states.includes("ALL")) {
    const pState = normaliseState(profile.state, t);
    if (!pState) v.missing.push("state");
    else if (!states.includes(pState)) fails.push(fmt(tx.state_only, { v: states.join(", ") }));
    else ok.push(fmt(tx.state_ok, { v: pState }));
  }

  for (const key of ["age", "annual_income", "land_acres"] as const) {
    const rng = c[key];
    if (!rng || (!isSet(rng.min) && !isSet(rng.max))) continue;
    if (!isSet(profile[key])) { v.missing.push(key); continue; }
    const val = Number(profile[key]);
    const lo = rng.min, hi = rng.max;
    if (isSet(lo) && val < (lo as number)) fails.push(fmt(tx.below_min, { label: tx[key], v: fmtNum(val), lim: fmtNum(lo as number) }));
    else if (isSet(hi) && val > (hi as number)) fails.push(fmt(tx.above_max, { label: tx[key], v: fmtNum(val), lim: fmtNum(hi as number) }));
    else {
      ok.push(fmt(tx.within, { label: tx[key], v: fmtNum(val) }));
      if (key === "age") general += 1;
    }
  }

  const gender = c.gender || "any";
  if (gender === "male" || gender === "female") {
    if (!has(profile.gender)) v.missing.push("gender");
    else if (profile.gender !== gender) fails.push(fmt(tx.gender_only, { v: tx[gender] }));
    else ok.push(fmt(tx.gender_ok, { v: tx[gender] }));
  }

  const allowed = c.occupation;
  if (allowed && allowed.length) {
    if (!has(profile.occupation)) v.missing.push("occupation");
    else {
      const mine = occupations(profile.occupation, t);
      if (!allowed.some((a) => mine.has(a))) fails.push(fmt(tx.one_of, { label: tx.occupation, v: allowed.join(" / ") }));
      else ok.push(fmt(tx.is, { label: tx.occupation, v: String(profile.occupation) }));
    }
  }

  const cats = c.social_category;
  if (cats && cats.length) {
    if (!has(profile.social_category)) v.missing.push("social_category");
    else if (!cats.includes(String(profile.social_category))) fails.push(fmt(tx.one_of, { label: tx.social_category, v: cats.join(" / ") }));
    else ok.push(fmt(tx.is, { label: tx.social_category, v: String(profile.social_category) }));
  }

  const marital = c.marital_status;
  if (marital && marital.length) {
    if (!has(profile.marital_status)) v.missing.push("marital_status");
    else {
      const ms = String(profile.marital_status);
      const mine = new Set([ms, ...(t.marital_implies[ms] || [])]);
      if (!marital.some((m) => mine.has(m))) fails.push(fmt(tx.one_of, { label: tx.marital_status, v: marital.map((m) => tx[m] ?? m).join(" / ") }));
      else ok.push(fmt(tx.is, { label: tx.marital_status, v: tx[ms] ?? ms }));
    }
  }

  const area = c.residence;
  if (area === "rural" || area === "urban") {
    if (!has(profile.residence)) v.missing.push("residence");
    else if (profile.residence !== area) fails.push(fmt(tx.flag_only, { v: tx[area] }));
    else ok.push(fmt(tx.is, { label: tx.residence, v: tx[area] }));
  }

  for (const flag of ["disability", "bpl", "minority"] as const) {
    if (c[flag] === true) {
      if (!isSet(profile[flag])) v.missing.push(flag);
      else if (!profile[flag]) fails.push(fmt(tx.flag_only, { v: tx[flag] }));
      else ok.push(fmt(tx.flag_ok, { v: tx[flag] }));
    }
  }

  const confirm: string[] = [];
  for (const req of c._requires || []) {
    const who = reqLabel(req, t, lang);
    const fld = req.field || req.key;
    if (req.op === "never") { fails.push(fmt(tx.flag_only, { v: who })); continue; }
    if (req.op === "confirm") { confirm.push(who); continue; }
    const met = checkRequirement(req, profile, t);
    if (met === null && req.op === "either" && !req.field) {
      // ask about the options the profile doesn't answer yet (BPL? category? ...)
      for (const o of req.options || []) {
        const of = o.field || o.key;
        if (checkRequirement(o, profile, t) === null && !v.missing.includes(of)) v.missing.push(of);
      }
    } else if (met === null) { if (!v.missing.includes(fld)) v.missing.push(fld); }
    else if (!met) fails.push(fmt(tx.flag_only, { v: who }));
    else if (req.soft) confirm.push(who);       // an inferred "any one of" group: met, but check the official list
    else ok.push(fmt(tx.flag_ok, { v: who }));
  }

  if (fails.length) { v.verdict = "no"; v.reasons = fails; }
  else if (v.missing.length || confirm.length) { v.verdict = "maybe"; v.reasons = [...ok, ...confirm]; }
  else if (!ok.length) { v.verdict = "maybe"; v.reasons = [tx.no_rules]; }
  else if (general === ok.length && !humanCriteria(scheme)) { v.verdict = "maybe"; v.reasons = [...ok, tx.general_only]; }
  else v.reasons = ok;
  return v;
}

function cmp(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;      // code-unit order, like Python's str comparison for BMP text
}

export function evaluate(profile: EProfile, schemes: BundleScheme[], t: Tables, lang = "en"): EngineVerdict[] {
  const out = schemes.map((s) => evaluateOne(profile, s, t, lang));
  out.sort((x, y) => ORDER[x.verdict] - ORDER[y.verdict] || x.missing.length - y.missing.length
    || y.reasons.length - x.reasons.length || cmp(x.name, y.name));
  return out;
}

/** "You may be eligible for ₹X/year", same rule as the API's money_total (one scheme per name). */
export function moneyTotal(verdicts: EngineVerdict[], bySlug: Record<string, BundleScheme>) {
  const total = (kind: EVerdict) => {
    const seen = new Set<string>();
    const pensions: Record<string, number> = {};   // one pension per group (a state widow pension includes IGNWPS)
    let amt = 0, n = 0;
    for (const v of verdicts) {
      if (v.verdict !== kind) continue;
      const s = bySlug[v.slug];
      const add = s && s.amount && (kind === "maybe" || v.reasons.length >= 2) ? s.amount : 0;
      const key = s ? s.name.toLowerCase() : v.slug;
      if (!add || seen.has(key)) continue;
      seen.add(key);
      if (s.pension_group) { pensions[s.pension_group] = Math.max(pensions[s.pension_group] || 0, add); continue; }
      amt += add; n += 1;
    }
    const groups = Object.values(pensions);
    return [amt + groups.reduce((a, b) => a + b, 0), n + groups.length] as const;
  };
  const [e, ne] = total("eligible");
  const [m, nm] = total("maybe");
  return { eligible_total: e, eligible_schemes: ne, maybe_total: m, maybe_schemes: nm };
}

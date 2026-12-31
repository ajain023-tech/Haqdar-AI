// API + types for "fight for the money" (F19-F22): rejection decoder, escalation ladder + RTI, scam screenshots,
// portal windows. Photos are sent only on tap and read in memory by the API; nothing here is stored on a server.
import { ApiError, API_URL, multipart, USE_MOCK } from "./api";
import { downloadPost } from "./journey";
import type { Check, CheckResult, Lang, Profile } from "./types";

const apiLang = (l: Lang | string) => (l === "hi" ? "hi" : "en");

async function getJson<T>(path: string): Promise<T> {
  let res: Response;
  try { res = await fetch(`${API_URL}${path}`); } catch { throw new ApiError(0, "network"); }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new ApiError(0, "network"); }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

// ------------------------------------------------------------------ F19 rejection decoder
export interface Decoded {
  reason_code: string;
  reason: string;
  fix_steps: string[];
  matched: string | null;
  by: "pattern" | "llm" | "none";
  portal_code: string | null;
  documents: { doc_id: string; label: string }[];
  can_reapply: boolean | null;
  reapply_note: string;
  source_url: string | null;
  read_text?: string | null;
}

export function decodeRejection(text: string, slug: string | null, lang: Lang): Promise<Decoded> {
  if (USE_MOCK) {
    return Promise.resolve({ reason_code: "income_certificate", reason: "Demo mode: your income certificate was not accepted.",
      fix_steps: ["Get a fresh income certificate from the tehsil / e-District portal."], matched: "income", by: "pattern",
      portal_code: null, documents: [{ doc_id: "income_certificate", label: "Income certificate" }], can_reapply: null,
      reapply_note: "Check the official page or ask the office whether you can apply again.", source_url: null });
  }
  return postJson("/rejection/decode", { text, slug: slug || undefined, lang: lang === "hinglish" ? "hinglish" : apiLang(lang) });
}

export function decodeRejectionPhoto(file: File, text: string, slug: string | null, lang: Lang): Promise<Decoded> {
  const form = new FormData();
  form.append("image", file, file.name || "letter");
  if (text.trim()) form.append("text", text);
  if (slug) form.append("slug", slug);
  form.append("lang", apiLang(lang));
  return multipart("/rejection/decode/image", form);
}

// ------------------------------------------------------------------ F20 escalation ladder + RTI
export interface LadderStep {
  id: "wait" | "follow_up" | "cpgrams" | "rti" | "first_appeal" | "second_appeal";
  title: string;
  detail: string;
  day: number;
  available_from: string | null;
  counts_from?: "applied" | "rti_filed";   // appeals count from the RTI filing date (Section 19(1))
  when_text?: string | null;               // "30 days after you file your RTI" when that date isn't known yet
  status: "now" | "later" | null;
  basis: "law" | "suggested";
  basis_note: string;
  source_url: string | null;
  action: "grievance" | "rti" | null;
}
export interface Ladder { slug: string; scheme: string; applied_on: string | null; current_step: string | null; steps: LadderStep[]; cpgrams_url: string; rti_online_url: string }

export function escalation(slug: string, appliedOn: string | null, lang: Lang, rtiFiledOn: string | null = null): Promise<Ladder> {
  const q = new URLSearchParams({ slug, lang: apiLang(lang) });
  if (appliedOn) q.set("applied_on", appliedOn);
  if (rtiFiledOn) q.set("rti_filed_on", rtiFiledOn);
  return getJson(`/escalation?${q}`);
}

export interface RtiLetter {
  subject: string;
  letter: string;
  addressed_to: string;
  section: string;
  fee: { text: string; central: boolean; fee_inr: number; sources: string[]; verify: boolean };
  act_source_url: string;
}
export function rtiBody(slug: string, appliedOn: string | null, lang: Lang) {
  return { slug, application_date: appliedOn || undefined, lang: apiLang(lang) };
}
export function rtiLetter(slug: string, appliedOn: string | null, lang: Lang): Promise<RtiLetter> {
  return postJson("/rti", rtiBody(slug, appliedOn, lang));
}
export function rtiPdf(slug: string, appliedOn: string | null): Promise<void> {
  return downloadPost("/rti/pdf", rtiBody(slug, appliedOn, "en"), "rti-application.pdf");
}

// ------------------------------------------------------------------ F21 scam screenshot
export function checkScreenshot(file: File, text: string, lang: Lang): Promise<CheckResult> {
  const form = new FormData();
  form.append("image", file, file.name || "screenshot");
  if (text.trim()) form.append("text", text);
  form.append("lang", apiLang(lang));
  return multipart("/check/image", form);
}

// ------------------------------------------------------------------ F22 portal windows
export interface PortalWindow {
  key: string;
  portal: string;
  title: string;
  state: string;
  kind: string;
  kind_label: string;
  opens: string | null;
  closes: string | null;
  status: "open" | "opens_soon" | "upcoming" | "closed" | "not_announced";
  days_left: number | null;
  days_to_open: number | null;
  closing_soon: boolean;
  message: string;
  source_url: string;
  last_checked: string | null;
  stale?: boolean;
  scheme_slugs: string[];
}
export interface PortalWindows { today: string; windows: PortalWindow[]; open_now: PortalWindow[] }

export function portalWindows(state: string | null, lang: Lang, slugs?: string[]): Promise<PortalWindows> {
  if (USE_MOCK) return Promise.resolve({ today: "", windows: [], open_now: [] });
  const q = new URLSearchParams({ lang: apiLang(lang) });
  if (state) q.set("state", state);
  if (slugs?.length) q.set("slugs", slugs.join(","));
  return getJson(`/portal-windows?${q}`);
}

// ------------------------------------------------------------------ practice application or referral
export interface ApplicationDraft {
  slug: string;
  name: string;
  route: "ready" | "gaps" | "refer" | "refused";
  submitted: false;
  warning: string;
  draft: { title: string; fields: { label: string; value: string }[]; text: string } | null;
  failed_rules: Check[];
  missing_info: { field: string; label: string; question: string }[];
  person_must_check: Check[];
  documents: { doc_id: string; label: string; have: boolean; where_to_get: { office: string; text: string; source_url: string } | null }[];
  documents_ready: boolean;
  spoken: string;
  source_url: string | null;
  referral: { to: string; reason: string; conditions: string[] };
}
const appBody = (slug: string, profile: Profile, have: string[], lang: string) => ({ slug, profile, have_documents: have, lang });
export function applicationDraft(slug: string, profile: Profile, have: string[], lang: Lang): Promise<ApplicationDraft> {
  return postJson("/application/draft", appBody(slug, profile, have, apiLang(lang)));
}
export function applicationPdf(slug: string, profile: Profile, have: string[]): Promise<void> {
  return downloadPost("/application/draft/pdf", appBody(slug, profile, have, "en"), "practice-application.pdf");
}

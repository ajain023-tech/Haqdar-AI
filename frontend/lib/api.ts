// API client for the Haqdar backend, with a contract-based mock fallback.
import { mockChat, mockEligibility, mockScheme, mockUpdates, mockVoice } from "./mock";
import type {
  ChatEvent, Check, CheckResult, Coverage, EligibilityResponse, GrievanceDraft, HouseholdResult, Lang, MemberResult, Profile,
  SchemeDetail, UpdateRow, Verdict, VoiceResult,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");
export const USE_MOCK = !API_URL || process.env.NEXT_PUBLIC_USE_MOCK === "1";

import { ApiError } from "./errors";
export { ApiError, errorKind, errorText, type ErrorKind } from "./errors";

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  } catch {
    throw new ApiError(0, "network");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

/** POST /chat as Server-Sent Events. Yields meta, token, revise, final, error. */
export async function* chat(message: string, opts: { lang?: Lang | "auto"; sessionId?: string; profile?: Profile } = {})
  : AsyncGenerator<ChatEvent> {
  const lang = opts.lang && opts.lang !== "auto" ? opts.lang : "auto";
  if (USE_MOCK) {
    yield* mockChat(message, lang === "auto" ? "en" : lang, opts.sessionId, opts.profile);
    return;
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ message, lang, session_id: opts.sessionId, profile: opts.profile, stream: true }),
    });
  } catch {
    throw new ApiError(0, "network");
  }
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const data = block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim()).join("");
      if (data) {
        try { yield JSON.parse(data) as ChatEvent; } catch { /* partial or malformed event: skip */ }
      }
    }
  }
}

/** POST /why: each rule of one scheme as ok / fail / unknown, with the official sentence behind it. */
export function why(slug: string, profile: Profile, lang: Lang = "en") {
  return json<{ slug: string; name: string; verdict: Verdict; checks: Check[]; source_url: string | null; note: string }>(
    "/why", { method: "POST", body: JSON.stringify({ slug, profile, lang: lang === "hi" || lang === "hinglish" ? lang : "en" }) });
}

export function eligibility(profile: Profile, lang: Lang = "en"): Promise<EligibilityResponse> {
  if (USE_MOCK) return mockEligibility(profile);
  // 300: enough to include ruled-out schemes for "why not" + nearest match
  return json<EligibilityResponse>("/eligibility", { method: "POST", body: JSON.stringify({ profile, lang, limit: 300 }) })
    .catch(async (e) => {
      if (!(e instanceof ApiError) || e.status !== 0) throw e;
      const { offlineEligibility } = await import("./offline");     // no network: the on-phone rule engine
      const res = await offlineEligibility(profile, lang);
      if (!res) throw e;
      return res;
    });
}

export async function scheme(slug: string): Promise<SchemeDetail | null> {
  if (USE_MOCK) return mockScheme(slug);
  try {
    return await json<SchemeDetail>(`/schemes/${encodeURIComponent(slug)}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

export async function updates(limit = 10): Promise<UpdateRow[]> {
  if (USE_MOCK) return mockUpdates();
  return (await json<{ updates: UpdateRow[] }>(`/updates?limit=${limit}`)).updates;
}

/** Step 1 of voice: audio -> transcript only, so the user can fix it before sending. */
export async function transcribe(audio: Blob, lang?: Lang): Promise<VoiceResult> {
  if (USE_MOCK) return mockVoice();
  const form = new FormData();
  form.append("audio", audio, "speech.webm");
  form.append("transcribe_only", "true");
  if (lang) form.append("lang", lang);
  let res: Response;
  try {
    res = await fetch(`${API_URL}/voice`, { method: "POST", body: form });
  } catch {
    throw new ApiError(0, "network");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  return res.json();
}

/** Text-to-speech for an answer: server voice (Sarvam) when configured, else null (browser speech is used). */
export async function speak(text: string, lang: Lang): Promise<string | null> {
  if (USE_MOCK) return null;
  const form = new FormData();
  form.append("audio", new Blob([], { type: "audio/webm" }), "empty.webm");
  form.append("transcript", text);
  form.append("lang", lang);
  form.append("speak_only", "true");
  try {
    const res = await fetch(`${API_URL}/voice`, { method: "POST", body: form });
    if (!res.ok) return null;
    return (await res.json()).audio_url ?? null;
  } catch {
    return null;
  }
}

/** Fake-scheme checker: does the scheme named in a forwarded message exist in official data? */
export function checkMessage(text: string, lang: "en" | "hi" = "en"): Promise<CheckResult> {
  if (USE_MOCK) {
    const official = /ujjwala|kisan|sumangala/i.test(text);
    return Promise.resolve({
      verdict: official ? "official" : "not_found", named: null, red_flags: /fee|otp|bit\.ly/i.test(text) ? ["asks for a fee"] : [],
      matches: official ? [{ slug: "pmuy", name: "Pradhan Mantri Ujjwala Yojana", state: "ALL", source_url: "https://www.myscheme.gov.in/schemes/pmuy", match: 1 }] : [],
      advice: official ? "This matches an official scheme." : "We couldn't find this scheme in official data.",
    });
  }
  return json<CheckResult>("/check", { method: "POST", body: JSON.stringify({ text, lang }) }).catch(async (e) => {
    if (!(e instanceof ApiError) || e.status !== 0) throw e;
    const { offlineCheck } = await import("./offline");
    const res = await offlineCheck(text, lang);
    if (!res) throw e;
    return res;
  });
}

export function coverage(): Promise<Coverage> {
  if (USE_MOCK) {
    return Promise.resolve({ total: { schemes: 5, with_rules: 5, verified: 0, stale: 0, with_amount: 3 }, states_covered: 1,
      states: [{ state: "Central", schemes: 4, with_rules: 4, verified: 0, stale: 0, with_amount: 2 },
               { state: "Uttar Pradesh", schemes: 1, with_rules: 1, verified: 0, stale: 0, with_amount: 1 }],
      official_total: 5204 });
  }
  return json("/coverage");
}

/** One family: shared facts + each member's own fields -> per-member schemes and a household total. */
export function household(shared: Profile, members: (Profile & { label?: string })[], lang: Lang = "en"): Promise<HouseholdResult> {
  return json("/household", { method: "POST", body: JSON.stringify({ shared, members, lang }) });
}

/** Helper mode: up to 100 profiles at once (ref = row number / code, never a name). */
export async function batchEligibility(profiles: (Profile & { ref?: string })[], lang: Lang = "en"): Promise<MemberResult[]> {
  return (await json<{ results: MemberResult[] }>("/eligibility/batch", { method: "POST", body: JSON.stringify({ profiles, lang }) })).results;
}

export function grievance(slug: string, issue: string, details: string, lang: "en" | "hi"): Promise<GrievanceDraft> {
  return json("/grievance", { method: "POST", body: JSON.stringify({ slug, issue, details: details || undefined, lang }) });
}

export async function schemeList(state?: string): Promise<{ slug: string; name: string; state: string | null; category: string | null }[]> {
  const qs = state ? `?state=${encodeURIComponent(state)}` : "";
  return (await json<{ schemes: { slug: string; name: string; state: string | null; category: string | null }[] }>(`/schemes${qs}`)).schemes;
}

// ---------------------------------------------------------------- endpoints that already existed without UI (P0.4)

/** Absolute URL of an API path (for links the browser opens itself: .ics, PDFs). */
export function apiUrl(path: string): string {
  return `${API_URL}${path}`;
}

export function reminderUrl(slug: string, lang: Lang = "en", daysBefore = 3): string {
  return apiUrl(`/schemes/${encodeURIComponent(slug)}/reminder.ics?days_before=${daysBefore}&lang=${lang === "hi" ? "hi" : "en"}`);
}

export interface Office { name: string; type: string; address?: string | null; district?: string | null;
  lat?: number | null; lng?: number | null; distance_km?: number | null }

export function offices(q: { state?: string; district?: string; lat?: number; lng?: number; type?: string; limit?: number }): Promise<Office[]> {
  if (USE_MOCK) return Promise.resolve([]);
  const qs = new URLSearchParams();
  Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== "") qs.set(k, String(v)); });
  return json(`/offices?${qs}`);
}

export interface DocCheckResult { ok: boolean; doc_type: string; issue_date?: string | null; expiry_date?: string | null;
  problems: { code: string; message: string }[]; advice: string }

/** Photo of one document -> right type? expired? The image is read in memory and never stored by the server. */
export async function checkDocument(slug: string, docName: string, file: File, lang: Lang = "en"): Promise<DocCheckResult> {
  if (USE_MOCK) return { ok: true, doc_type: docName, problems: [], advice: "Demo mode: not checked." };
  const form = new FormData();
  form.append("image", file, file.name || "document");
  form.append("slug", slug);
  form.append("doc_name", docName);
  form.append("lang", lang === "hi" ? "hi" : "en");
  return multipart("/documents/check", form);
}

export async function multipart<T>(path: string, form: FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method: "POST", body: form });
  } catch {
    throw new ApiError(0, "network");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

/** "This verdict looks wrong": eligibility fields only go with it. */
export function sendFeedback(slug: string, verdict: Verdict, reason: string, profile: Profile): Promise<{ id: string }> {
  if (USE_MOCK) return Promise.resolve({ id: "mock" });
  return json("/feedback", { method: "POST", body: JSON.stringify({ slug, verdict_shown: verdict, reason, profile }) });
}

export interface AlertsConfig { push: boolean; vapid_public_key: string | null; whatsapp: boolean }

export function alertsConfig(): Promise<AlertsConfig> {
  if (USE_MOCK) return Promise.resolve({ push: false, vapid_public_key: null, whatsapp: false });
  return json("/alerts/config");
}

export function alertsSubscribe(subscription: PushSubscriptionJSON, profile: Profile, lang: Lang): Promise<{ id: string }> {
  return json("/alerts/subscribe", { method: "POST", body: JSON.stringify({
    channel: "push", endpoint: JSON.stringify(subscription), profile, lang: lang === "hi" ? "hi" : "en" }) });
}

export async function alertsUnsubscribe(id: string): Promise<void> {
  const res = await fetch(`${API_URL}/alerts/${encodeURIComponent(id)}`, { method: "DELETE" }).catch(() => null);
  if (!res || (!res.ok && res.status !== 404)) throw new ApiError(res?.status ?? 0, "unsubscribe failed");
}

export interface BatchTotals { beneficiaries: number; with_eligible: number; eligible_total: number;
  by_group: Record<string, { beneficiaries: number; with_eligible: number; eligible_total: number }>;
  top_schemes: { slug: string; name: string; beneficiaries: number }[] }

export function saveBatch(rows: { ref?: string; group?: string; profile: Profile; applied?: string[]; documents?: string[] }[], label: string, lang: Lang)
  : Promise<{ id: string; totals: BatchTotals }> {
  return json("/batches", { method: "POST", body: JSON.stringify({ rows, label, lang: lang === "hi" ? "hi" : "en" }) });
}

export function batchPdfUrl(id: string): string {
  return apiUrl(`/batches/${encodeURIComponent(id)}/pdf`);
}

export interface ReviewItem { slug: string; name: string; state?: string | null; verification?: string | null;
  extracted_by?: string | null; criteria: Record<string, unknown>; source_url?: string | null; feedback: number }
export interface ReviewQueue { counts: Record<string, number>; drafts: ReviewItem[]; changed_since_verification: ReviewItem[];
  feedback: { slug: string; count: number; verdicts: Record<string, number>;
    latest: { reason: string; verdict_shown?: string; created_at?: string }[] }[] }

export function adminReview(token: string): Promise<ReviewQueue> {
  return json("/admin/review", { headers: { "X-Admin-Token": token } });
}

export function adminDecide(token: string, slug: string, action: "approve" | "edit" | "reject",
  criteria?: Record<string, unknown>): Promise<Record<string, unknown>> {
  return json(`/admin/review/${encodeURIComponent(slug)}`, { method: "POST", headers: { "X-Admin-Token": token },
    body: JSON.stringify({ action, criteria }) });
}

export function health(): Promise<{ status: string; version: string; db: boolean; store: string; llm: string }> {
  return json("/health");
}

export function adminIngestStatus(token: string): Promise<{ running: boolean; last: unknown }> {
  return json("/admin/ingest", { headers: { "X-Admin-Token": token } });
}

export function adminIngest(token: string, body: { source: "hf" | "scraper"; slugs?: string[]; state?: string; limit?: number })
  : Promise<{ accepted: boolean; source: string }> {
  return json("/admin/ingest", { method: "POST", headers: { "X-Admin-Token": token }, body: JSON.stringify(body) });
}

export interface SearchHit { slug: string; name: string; section: string; lang: string; text: string; score: number;
  source_url?: string | null; scores?: Record<string, number> }

export function searchDebug(query: string, mode: "vector" | "hybrid" | "rerank", state?: string, k = 5)
  : Promise<{ hits: SearchHit[]; [k: string]: unknown }> {
  return json("/search", { method: "POST", body: JSON.stringify({ query, mode, state: state || undefined, k }) });
}

export interface SavedBatch { id: string; label: string; created_at: string; totals: BatchTotals & { top_schemes: { slug: string; name: string; beneficiaries: number }[] };
  results: { ref: string; group: string | null; profile: Profile; counts: { eligible: number; maybe: number };
    money: { eligible_total: number }; eligible: { slug: string; name: string; benefit_amount?: number | null; documents_required?: string[] }[];
    maybe: { slug: string; name: string }[] }[] }

export function getBatch(id: string): Promise<SavedBatch> {
  return json(`/batches/${encodeURIComponent(id)}`);
}

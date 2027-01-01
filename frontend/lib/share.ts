// Shareable result links carry only eligibility fields (never names, phone numbers or IDs),
// base64url-encoded in the URL: /result?p=<profile>.
import type { Profile } from "./types";

// Every eligibility field (same list as backend/rules/profile.py PROFILE_FIELDS; tests/share.test.mjs checks it).
// A field missing here was silently dropped from links and the saved profile (pregnant, children, education, ...).
export const PROFILE_FIELDS: (keyof Profile)[] = ["state", "age", "gender", "occupation", "annual_income", "land_acres",
  "social_category", "disability", "bpl", "marital_status", "residence", "minority", "education", "pregnant", "children",
  "girl_children", "ration_card", "ex_serviceman", "labour_card", "family_death", "marriage_planned"];
const FIELDS = PROFILE_FIELDS;

const SAVED_KEY = "haqdar.profile";

/** The profile kept on this device only (no login, nothing sent anywhere until the user asks). */
export function saveProfile(p: Profile): void {
  localStorage.setItem(SAVED_KEY, JSON.stringify(clean(p as Record<string, unknown>)));
}

export function loadProfile(): Profile | null {
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    return raw ? clean(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

export function forgetProfile(): void {
  localStorage.removeItem(SAVED_KEY);
}

function clean(p: Record<string, unknown>): Profile {
  const out: Record<string, unknown> = {};
  for (const f of FIELDS) if (p[f] !== undefined && p[f] !== null && p[f] !== "") out[f] = p[f];
  return out as Profile;
}

export function encodeProfile(p: Profile): string {
  const json = JSON.stringify(clean(p as Record<string, unknown>));
  const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(json)));
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function decodeProfile(s: string | null): Profile | null {
  if (!s) return null;
  try {
    const b64 = s.replace(/-/g, "+").replace(/_/g, "/");
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    return clean(JSON.parse(new TextDecoder().decode(bytes)));
  } catch {
    return null;
  }
}

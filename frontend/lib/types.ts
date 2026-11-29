// Types for the frozen API contract (see README "API contract").

export type Lang = "en" | "hi" | "hinglish" | "mr" | "bn" | "gu" | "pa" | "or" | "ta" | "te" | "kn" | "ml";
export type Verdict = "eligible" | "maybe" | "no";
export type Verification = "verified" | "auto" | "stale";

export interface Profile {
  state?: string;
  age?: number;
  gender?: "male" | "female" | "other";
  occupation?: string;
  annual_income?: number;
  land_acres?: number;
  social_category?: "SC" | "ST" | "OBC" | "General" | "EWS";
  disability?: boolean;
  bpl?: boolean;
  marital_status?: "never_married" | "married" | "widowed" | "divorced" | "separated";
  residence?: "rural" | "urban";
  minority?: boolean;
}

export interface Citation {
  n: number;
  slug: string;
  name: string;
  section: string;
  source_url: string | null;
  last_checked: string | null;
  verification: Verification;
  snippet: string;
}

export interface Answer {
  text: string;
  lang: Lang;
  citations: Citation[];
  refused: boolean;
  disclaimer: string;
}

export interface SchemeCard {
  slug: string;
  name: string;
  name_hi?: string | null;
  state?: string | null;
  category?: string | null;
  verdict: Verdict | null;
  reasons: string[];
  missing: string[];
  also_check?: string[];
  benefits: string;
  documents_required: string[];
  source_url: string | null;
  last_checked: string | null;
  verification: Verification | null;
  benefit_amount?: number | null;
  apply_mode?: string[];
  closes_on?: string | null;
  closed?: boolean | null;
}

export interface FollowUp {
  field: string;
  question: string;
  affects?: number;
  options?: string[];
}

export interface ChatFinal {
  session_id: string;
  lang: Lang;
  intent: "find_schemes" | "scheme_question";
  profile: Profile;
  answer: Answer;
  schemes: SchemeCard[];
  follow_up: FollowUp | null;
  cached: boolean;
  timings_ms?: Record<string, number>;
  trace_id?: string;
}

export type ChatEvent =
  | { type: "meta"; session_id: string; lang: Lang; intent: string; profile: Profile }
  | { type: "token"; text: string }
  | { type: "revise"; text: string }
  | ({ type: "final" } & ChatFinal)
  | { type: "error"; detail: string };

export interface EligibilityItem {
  slug: string;
  name: string;
  verdict: Verdict;
  reasons: string[];
  missing: string[];
  also_check?: string[];
  source_url: string | null;
  last_checked: string | null;
  verification: Verification | null;
  benefit_amount?: number | null;
  documents_required?: string[];
  apply_mode?: string[];
  state?: string | null;
  category?: string | null;
  nearest?: { slug: string; name: string; verdict: Verdict } | null;
  closes_on?: string | null;
  closed?: boolean | null;
}

export interface MemberResult {
  label?: string;
  ref?: string;
  profile: Profile;
  eligible: { slug: string; name: string; benefit_amount?: number | null; reasons: string[]; closes_on?: string;
              source_url?: string | null; documents_required?: string[] }[];
  maybe: { slug: string; name: string; missing: string[] }[];
  counts: { eligible: number; maybe: number };
  money: { eligible_total: number };
}

export interface HouseholdResult {
  members: MemberResult[];
  money: { eligible_total: number };
}

export interface GrievanceDraft {
  subject: string;
  letter: string;
  common_reasons: string[];
  next_steps: string[];
  file_at: string;
  office: string;
}

export interface Money {
  eligible_total: number;
  eligible_schemes: number;
  maybe_total: number;
  maybe_schemes: number;
}

export interface EligibilityResponse {
  profile: Profile;
  counts: Record<Verdict, number>;
  schemes: EligibilityItem[];
  follow_up: FollowUp | null;
  money?: Money | null;
}

export interface CheckResult {
  verdict: "official" | "similar" | "not_found";
  named: string | null;
  matches: { slug: string; name: string; state: string | null; source_url: string | null; match: number }[];
  red_flags: string[];
  advice: string;
}

export interface CoverageRow {
  state: string;
  schemes: number;
  with_rules: number;
  verified: number;
  stale: number;
  with_amount: number;
}

export interface Coverage {
  total: Omit<CoverageRow, "state">;
  states_covered: number;
  states: CoverageRow[];
  official_total: number | null;
}

export interface SchemeDetail {
  slug: string;
  name: string;
  name_hi?: string | null;
  ministry?: string | null;
  state: string;
  category?: string | null;
  benefits?: string | null;
  documents_required: string[];
  criteria: Record<string, unknown>;
  verification: Verification;
  status: string;
  source_url: string | null;
  pdf_url?: string | null;
  last_checked: string | null;
  data_credit?: string;
  apply_steps?: { mode: string; steps: string[] }[];
  eligibility_text?: string | null;
  exclusions_text?: string | null;
  evidence?: Record<string, string>;
  apply_mode?: string[];
  benefit_amount?: number | null;
  closes_on?: string | null;
  closed?: boolean | null;
}

export interface UpdateRow {
  id: number;
  run_at: string;
  added: number;
  updated: number;
  inactive: number;
  details: { summary?: string; new?: string[]; updated?: string[]; inactive?: string[]; source?: string };
}

export interface VoiceResult extends Partial<ChatFinal> {
  transcript: string;
  audio_url?: string | null;
}

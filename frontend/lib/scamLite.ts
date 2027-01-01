// Offline scam check rules: a small port of backend/features/scam.py (normalising, advice, links, verdict).
// No imports, so the node tests (frontend/tests/scam.test.mjs) load it directly.

const INVISIBLE = /[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/g;
const CONFUSABLES: Record<string, string> = {
  "а": "a", "в": "b", "с": "c", "ԁ": "d", "е": "e", "ё": "e", "һ": "h", "і": "i", "ї": "i", "ј": "j", "к": "k",
  "ӏ": "l", "м": "m", "н": "h", "о": "o", "р": "p", "ԛ": "q", "ѕ": "s", "т": "t", "у": "y", "х": "x", "ү": "y",
  "ԝ": "w", "ɡ": "g", "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p",
  "τ": "t", "υ": "u", "χ": "x", "ω": "w", "ѵ": "v", "ɑ": "a", "ı": "i",
};
const SENSITIVE = new Set(["otp", "upi", "pin", "mpin", "cvv", "kyc", "atm"]);
const DIGIT_AS_LETTER: Record<string, string> = { "0": "o", "1": "i", "7": "t", "5": "s" };

function collapse(m: string): string {
  const word = m.replace(/[^a-z0-9]/g, "");
  const cand = word.replace(/[0157]/g, (d) => DIGIT_AS_LETTER[d]);
  return SENSITIVE.has(cand) ? cand : m;
}

/** Lower-case text with tricks undone: ＯＴＰ, zero-width spaces, Cyrillic look-alikes, "O.T.P", "O T P", "0TP". */
export function normaliseText(text: string): string {
  let t = (text || "").normalize("NFKC").replace(INVISIBLE, "").toLowerCase();
  t = [...t].map((ch) => CONFUSABLES[ch] ?? ch).join("");
  t = t.replace(/(?<![\w])(?:[a-z0-9][.\-_*·•|/]{1,3}){1,4}[a-z0-9](?![\w])/g, collapse);
  t = t.replace(/(?<![\w])(?:[a-z0-9]\s{1,3}){1,4}[a-z0-9](?![\w])/g, collapse);
  t = t.replace(/(?<![\w])[o0][t7]p(?![\w])/g, "otp");
  return t.replace(/ओ[\s.\-_*]*टी[\s.\-_*]*पी/g, "ओटीपी");
}

const ADVICE_NEG = /\b(never|don'?t|do not|dont|not to|mat|nahi|nahin|kabhi na)\b|किसी\s*(को|से)\s*(न|ना|मत)(?![\u0900-\u097F])|(?<![\u0900-\u097F])(मत|कभी न|न)(?![\u0900-\u097F])/i;
const ADVICE_VERB = /\b(share|give|tell|disclose|send|reveal|bata\w*|bhej\w*|de|dein|do)\b|बता|साझा|भेज|(?<![\u0900-\u097F])दें(?![\u0900-\u097F])|asks? for/i;
const CLAUSES = /[.!?।;\n]+|,\s*(?:but|lekin|par|magar)\s|\s(?:but|lekin|magar)\s|\sलेकिन\s|\sमगर\s/i;

/** Drop the clauses that warn against sharing something; a real request after a warning stays. */
export function withoutAdvice(low: string): string {
  return low.split(CLAUSES).filter((c) => c && !(ADVICE_NEG.test(c) && ADVICE_VERB.test(c))).join(" . ");
}

const FLAGS: [string, RegExp][] = [
  ["otp", /\botp\b|ओटीपी|one[- ]time password/i],
  ["pin", /upi\s*pin|\bm?pin\b|पिन|\bcvv\b/i],
  ["fee", /fee|शुल्क|फीस|₹\s*\d+\s*(jama|जमा)/i],
  ["short", /bit\.ly|tinyurl|cutt\.ly|t\.co\//i],
  ["hurry", /aaj hi|आज ही|last date today|limited seats|सीमित/i],
];
export const FLAG_TEXT: Record<string, [string, string]> = {
  otp: ["asks for an OTP: never share it", "ओटीपी माँगता है: कभी न बताएँ"],
  pin: ["asks for a PIN: you only enter a PIN to pay", "पिन माँगता है: पिन सिर्फ़ पैसे भेजने के लिए डलता है"],
  fee: ["asks for a fee: applying is free", "शुल्क माँगता है: आवेदन मुफ़्त है"],
  short: ["has a short link: don't click", "छोटा लिंक है: क्लिक न करें"],
  hurry: ["pushes you to hurry", "जल्दी करने का दबाव"],
  lookalike: ["has a link that imitates a government address: don't open it", "सरकारी पते की नकल वाला लिंक है: न खोलें"],
};

export function liteFlags(text: string): string[] {
  const low = withoutAdvice(normaliseText(text));
  return FLAGS.filter(([, re]) => re.test(low)).map(([code]) => code);
}

const HOST_RE = /(?:https?:\/\/)?((?:[\p{L}\p{N}](?:[\p{L}\p{N}-]*[\p{L}\p{N}])?\.)+[a-z]{2,24})/giu;

/** Kind of each link: official (.gov.in / .nic.in), lookalike (non-Latin letters, punycode, gov.in in the wrong
 *  place) or other. */
export function linkKinds(text: string): string[] {
  const out: string[] = [];
  for (const m of (text || "").matchAll(HOST_RE)) {
    const host = m[1].toLowerCase().replace(/^www\./, "");
    if (/^[\d.]+$/.test(host)) continue;
    // eslint-disable-next-line no-control-regex
    if (/[^\x00-\x7f]/.test(host) || host.split(".").some((l) => l.startsWith("xn--"))) out.push("lookalike");
    else if (/(^|\.)(gov|nic)\.in$/.test(host)) out.push("official");
    else if (/gov[.-]in[.-]|gov-in|govin/.test(host)) out.push("lookalike");
    else out.push("other");
  }
  return out;
}

/** Green needs a real scheme AND an official link, with no red flag: a copied scheme name alone is not enough. */
export function level(verdict: string, flags: string[], kinds: string[]): "green" | "yellow" | "red" {
  if (kinds.includes("lookalike") || flags.some((f) => f === "otp" || f === "pin" || f === "fee")) return "red";
  if (flags.length && verdict !== "official") return "red";
  if (verdict === "official" && !flags.length && kinds.length && kinds.every((k) => k === "official")) return "green";
  return "yellow";
}

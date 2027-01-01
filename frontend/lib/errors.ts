// API errors and the message a person sees for each: rate limit, server error, no internet. No imports, so the
// node tests (frontend/tests/*.test.mjs) can load it directly.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export type ErrorKind = "rate" | "server" | "network";

/** Which of the three things went wrong: rate limit (429), no internet (fetch failed / browser offline), or the server. */
export function errorKind(e: unknown, online: boolean = typeof navigator === "undefined" ? true : navigator.onLine !== false)
  : ErrorKind {
  if (!online) return "network";
  if (e instanceof ApiError) return e.status === 429 ? "rate" : e.status === 0 ? "network" : "server";
  if (e instanceof TypeError) return "network";      // fetch() rejects with TypeError when the network is down
  return "server";
}

const ERROR_TEXT: Record<"en" | "hi", Record<ErrorKind, string>> = {
  en: {
    rate: "Too many requests right now. Please wait a minute and try again.",
    server: "Something went wrong on our side. Please try again in a little while.",
    network: "No internet connection. Check your internet and try again.",
  },
  hi: {
    rate: "अभी बहुत सारे अनुरोध हैं। कृपया एक मिनट रुककर फिर कोशिश करें।",
    server: "हमारी तरफ़ से कुछ गड़बड़ हुई। कृपया थोड़ी देर बाद फिर कोशिश करें।",
    network: "इंटरनेट कनेक्शन नहीं है। इंटरनेट जाँचें और फिर कोशिश करें।",
  },
};

/** Friendly text for an API error: a different message for rate limit, server error and no internet. */
export function errorText(e: unknown, lang: string): string {
  const L = lang === "hi" ? "hi" : "en";
  const kind = errorKind(e);
  if (kind === "server" && e instanceof ApiError) {
    if (e.status === 503 && e.message && e.message !== "Service Unavailable") {
      return L === "hi" ? "यह सुविधा अभी सर्वर पर चालू नहीं है।" : "This feature isn't switched on on the server yet.";
    }
    if (e.status >= 400 && e.status < 500 && e.message) return e.message;   // a clear 4xx message from the API
  }
  return ERROR_TEXT[L][kind];
}

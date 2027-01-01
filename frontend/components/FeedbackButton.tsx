"use client";
// "This verdict looks wrong" -> modal -> POST /feedback. Only eligibility fields are sent; the server also strips
// phone / Aadhaar-like numbers and e-mails from the reason.
import { useEffect, useRef, useState } from "react";
import { errorText, sendFeedback } from "@/lib/api";
import type { Profile, Verdict } from "@/lib/types";
import { PROFILE_FIELDS } from "@/lib/share";
import { usePrefs } from "./Prefs";

const FIELDS = PROFILE_FIELDS;

const L = {
  en: { open: "This verdict looks wrong", title: "Tell us what's wrong", shown: "We said", reason: "What should it be, and why? (optional)",
        privacy: "Only your eligibility details (age, state, work…) are sent. Don't write your name, phone or Aadhaar.",
        send: "Send", cancel: "Cancel", thanks: "Thank you. A person will check this scheme's rules." },
  hi: { open: "यह नतीजा ग़लत लगता है", title: "बताइए क्या ग़लत है", shown: "हमने कहा", reason: "क्या होना चाहिए, और क्यों? (वैकल्पिक)",
        privacy: "सिर्फ़ पात्रता की जानकारी (उम्र, राज्य, काम…) भेजी जाती है। अपना नाम, फ़ोन या आधार न लिखें।",
        send: "भेजें", cancel: "रद्द करें", thanks: "धन्यवाद। कोई व्यक्ति इस योजना के नियम जाँचेगा।" },
};

export function FeedbackButton({ slug, name, verdict, profile }: { slug: string; name: string; verdict: Verdict; profile: Profile }) {
  const { lang, t } = usePrefs();
  const l = L[lang];
  const dialog = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { if (state === "done") { const id = setTimeout(() => dialog.current?.close(), 1800); return () => clearTimeout(id); } }, [state]);

  async function submit() {
    setState("busy");
    setErr(null);
    const clean: Profile = {};
    for (const f of FIELDS) if (profile[f] !== undefined) (clean as Record<string, unknown>)[f] = profile[f];
    try {
      await sendFeedback(slug, verdict, reason.trim().slice(0, 1000), clean);
      setState("done");
    } catch (e) {
      setErr(errorText(e, lang));
      setState("idle");
    }
  }

  return (
    <>
      <button type="button" className="text-xs text-stone-500 underline" onClick={() => { setState("idle"); dialog.current?.showModal(); }}>
        ⚑ {l.open}
      </button>
      <dialog ref={dialog} className="m-auto w-[min(92vw,28rem)] rounded-2xl p-0 backdrop:bg-black/40">
        <div className="space-y-3 p-4">
          <h2 className="text-lg font-semibold">{l.title}</h2>
          <p className="text-sm">{name} — {l.shown}: <b>{t[verdict]}</b></p>
          {state === "done" ? <p className="text-emerald-800" role="status">✓ {l.thanks}</p> : (
            <>
              <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000}
                placeholder={l.reason} className="w-full rounded-xl border border-stone-300 p-2 text-sm" />
              <p className="text-xs text-stone-500">🔒 {l.privacy}</p>
              {err && <p className="text-sm text-rose-800">{err}</p>}
              <div className="flex gap-2">
                <button type="button" className="btn-primary flex-1" disabled={state === "busy"} onClick={submit}>{l.send}</button>
                <button type="button" className="btn-secondary" onClick={() => dialog.current?.close()}>{l.cancel}</button>
              </div>
            </>
          )}
        </div>
      </dialog>
    </>
  );
}

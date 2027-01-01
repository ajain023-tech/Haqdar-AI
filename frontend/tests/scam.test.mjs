// Fix 4 (offline check): same rules as backend/features/scam.py for the most common cases.
import { test } from "node:test";
import assert from "node:assert/strict";
import { level, liteFlags, linkKinds, normaliseText } from "../lib/scamLite.ts";

test("disguised OTP is caught", () => {
  for (const t of ["Send your O.T.P", "share 0TP now", "batao O T P", "send ＯＴＰ", "send O\u200bT\u200bP", "ओ.टी.पी भेजें"]) {
    assert.ok(liteFlags(t).includes("otp"), `${t} -> ${normaliseText(t)}`);
  }
  assert.ok(!liteFlags("Footpath vendors can apply").includes("otp"));
});

test("safety advice is not a request", () => {
  for (const t of ["Never share your OTP with anyone.", "अपना ओटीपी किसी को न बताएं", "OTP kisi ko mat batao"]) {
    assert.deepEqual(liteFlags(t).filter((f) => f === "otp" || f === "pin"), [], t);
  }
  assert.ok(liteFlags("Never share OTP with strangers, but send the OTP to this number").includes("otp"));
});

test("homoglyph links are look-alikes", () => {
  assert.deepEqual(linkKinds("check pmkis\u0430n.gov.in now"), ["lookalike"]);
  assert.deepEqual(linkKinds("apply at https://pmkisan.gov.in"), ["official"]);
});

test("green needs an official link", () => {
  assert.equal(level("official", [], []), "yellow");
  assert.equal(level("official", [], ["official"]), "green");
  assert.equal(level("official", [], ["lookalike"]), "red");
  assert.equal(level("official", ["otp"], ["official"]), "red");
  assert.equal(level("not_found", [], []), "yellow");
});

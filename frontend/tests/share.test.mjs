// Fix 5: share links and the saved profile keep every profile field (pregnant, children, education, ...).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { decodeProfile, encodeProfile, PROFILE_FIELDS } from "../lib/share.ts";

const FULL = {
  state: "Rajasthan", age: 24, gender: "female", occupation: "labourer", annual_income: 90000, land_acres: 0.5,
  social_category: "SC", disability: false, bpl: true, marital_status: "married", residence: "rural", minority: false,
  education: "secondary", pregnant: true, children: 2, girl_children: 1, ration_card: "PHH", ex_serviceman: false,
  labour_card: true, family_death: false, marriage_planned: false,
};

test("every field survives a share link", () => {
  assert.deepEqual(decodeProfile(encodeProfile(FULL)), FULL);
});

test("false and 0 are kept (they are answers)", () => {
  const p = { state: "Bihar", children: 0, girl_children: 0, pregnant: false };
  assert.deepEqual(decodeProfile(encodeProfile(p)), p);
});

test("same fields as the backend profile", () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const py = readFileSync(join(here, "..", "..", "backend", "rules", "profile.py"), "utf8");
  const block = py.match(/PROFILE_FIELDS = \[([\s\S]*?)\]/)[1];
  const backend = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  assert.deepEqual([...PROFILE_FIELDS].sort(), backend.sort());
});

test("unknown keys (names, phone numbers) are dropped", () => {
  assert.deepEqual(decodeProfile(encodeProfile({ state: "Goa", name: "X", phone: "9" })), { state: "Goa" });
});

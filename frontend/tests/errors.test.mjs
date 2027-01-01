// Fix 1: rate limit, server error and no internet each get their own message.
import { test } from "node:test";
import assert from "node:assert/strict";
import { ApiError, errorKind, errorText } from "../lib/errors.ts";

test("kinds", () => {
  assert.equal(errorKind(new ApiError(429, "x")), "rate");
  assert.equal(errorKind(new ApiError(500, "x")), "server");
  assert.equal(errorKind(new ApiError(503, "x")), "server");
  assert.equal(errorKind(new ApiError(0, "network")), "network");
  assert.equal(errorKind(new TypeError("Failed to fetch")), "network");
  assert.equal(errorKind(new ApiError(500, "x"), false), "network");   // browser says offline
  assert.equal(errorKind(new Error("boom")), "server");
});

test("three different messages", () => {
  const msgs = [new ApiError(429, ""), new ApiError(500, ""), new ApiError(0, "")].map((e) => errorText(e, "en"));
  assert.equal(new Set(msgs).size, 3);
  assert.match(msgs[0], /wait/i);
  assert.match(msgs[2], /internet/i);
  const hi = [new ApiError(429, ""), new ApiError(500, ""), new ApiError(0, "")].map((e) => errorText(e, "hi"));
  assert.equal(new Set(hi).size, 3);
});

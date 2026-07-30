import assert from "node:assert/strict";
import test from "node:test";

import { makePlotlyTraceUid } from "../src/lib/plotlyUid.ts";

test("makePlotlyTraceUid is selector-safe and deterministic", () => {
  const parts = ["Давление: датчик 1", "trace / primary", 0];
  const uid = makePlotlyTraceUid(...parts);

  assert.equal(uid, makePlotlyTraceUid(...parts));
  assert.match(uid, /^[A-Za-z][A-Za-z0-9_-]*$/);
  assert.doesNotMatch(uid, /[:\s/]/u);
});

test("makePlotlyTraceUid preserves part and type boundaries in its hash", () => {
  const uids = [
    makePlotlyTraceUid("a", "bc"),
    makePlotlyTraceUid("ab", "c"),
    makePlotlyTraceUid("1"),
    makePlotlyTraceUid(1),
    makePlotlyTraceUid({ b: 2, a: 1 }),
    makePlotlyTraceUid({ a: 1, b: 2 }),
  ];

  assert.notEqual(uids[0], uids[1]);
  assert.notEqual(uids[2], uids[3]);
  assert.equal(uids[4], uids[5]);
  assert.equal(new Set(uids.slice(0, 5)).size, 5);
});

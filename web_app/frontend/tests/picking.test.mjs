import assert from "node:assert/strict";
import test from "node:test";

import {
  formatHour,
  formatTimestamp,
  markerHour,
  nearestHourIndex,
  parseHour,
} from "../src/picking.ts";

test("parses localized manual hour values and formats them compactly", () => {
  assert.equal(parseHour(" 60,7578 "), 60.7578);
  assert.equal(parseHour(""), null);
  assert.ok(Number.isNaN(parseHour("not-a-number")));
  assert.equal(formatHour(60.75), "60.75");
  assert.equal(formatHour(Number.POSITIVE_INFINITY), "");
});

test("snaps to nearest point with deterministic tie handling", () => {
  assert.equal(nearestHourIndex(2.5, [0, 2, 3, 8]), 1);
  assert.equal(nearestHourIndex(7.9, [0, 2, 3, 8]), 3);
  assert.equal(nearestHourIndex(1, []), null);
  assert.equal(nearestHourIndex(Number.NaN, [0, 1]), null);
});

test("falls back safely for unsorted or partially invalid hour arrays", () => {
  assert.equal(nearestHourIndex(2.8, [5, Number.NaN, 3, 0]), 2);
  assert.equal(nearestHourIndex(4.6, [5, 1, 3]), 0);
});

test("maps markers only when timestamp and finite hour are aligned", () => {
  const timestamps = ["2026-01-01T00:00:00", "2026-01-01T01:00:00"];
  assert.equal(markerHour(timestamps[1], timestamps, [0, 1]), 1);
  assert.equal(markerHour("missing", timestamps, [0, 1]), null);
  assert.equal(markerHour(timestamps[1], timestamps, [0, Number.NaN]), null);
});

test("formats ISO timestamps without unintended timezone conversion", () => {
  assert.equal(
    formatTimestamp("2026-07-17T08:09:10+07:00"),
    "17.07.2026 08:09:10",
  );
  assert.equal(formatTimestamp(null), "—");
});

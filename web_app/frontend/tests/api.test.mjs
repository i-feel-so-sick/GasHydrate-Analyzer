import assert from "node:assert/strict";
import test from "node:test";

import { analyzeInstallation, inspectFile } from "../src/lib/api.ts";

test("sends column and unit overrides in installation analysis", async (context) => {
  const originalFetch = globalThis.fetch;
  context.after(() => {
    globalThis.fetch = originalFetch;
  });

  let capturedUrl = "";
  let capturedRequest;
  globalThis.fetch = async (url, request) => {
    capturedUrl = String(url);
    capturedRequest = request;
    return new Response(JSON.stringify({ file_token: "test-token" }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  const controller = new AbortController();
  await analyzeInstallation(
    new File(["data"], "sample.xlsx"),
    "autoclave",
    "Timestamp",
    { pressure: "P" },
    { pressure: "кПа", gas_temperature: "K" },
    controller.signal,
  );

  assert.equal(capturedUrl, "/api/installations/analyze");
  assert.equal(capturedRequest.method, "POST");
  assert.equal(capturedRequest.signal, controller.signal);
  const payload = JSON.parse(capturedRequest.body.get("request"));
  assert.deepEqual(payload, {
    installation: "autoclave",
    time_column: "Timestamp",
    column_overrides: { pressure: "P" },
    unit_overrides: { pressure: "кПа", gas_temperature: "K" },
  });
});

test("formats structured server validation errors for the user", async (context) => {
  const originalFetch = globalThis.fetch;
  context.after(() => {
    globalThis.fetch = originalFetch;
  });

  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        detail: [
          {
            loc: ["body", "request", "unit_overrides", "pressure"],
            msg: "Unknown pressure unit",
          },
        ],
      }),
      { status: 422, headers: { "content-type": "application/json" } },
    );

  await assert.rejects(
    inspectFile(new File(["data"], "sample.xlsx")),
    /request → unit_overrides → pressure: Unknown pressure unit/,
  );
});

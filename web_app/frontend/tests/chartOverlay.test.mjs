import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

// Production source uses extensionless imports, as expected by TypeScript and
// Vite. Node's native TypeScript runner needs the source extension explicitly.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      specifier === "./lib/plotlyUid" &&
      context.parentURL?.endsWith("/src/chartOverlay.ts")
    ) {
      return nextResolve("./lib/plotlyUid.ts", context);
    }
    return nextResolve(specifier, context);
  },
});

const { buildOverlayChart, getChartUnit } = await import(
  "../src/chartOverlay.ts"
);

function chart(id, yAxisTitle, overrides = {}) {
  return {
    id,
    title: overrides.title ?? id,
    description: "",
    role: overrides.role ?? null,
    traces: overrides.traces ?? [
      {
        type: "scattergl",
        mode: "lines",
        name: overrides.traceName ?? id,
        x: [0, 1],
        y: [1, 2],
      },
    ],
    layout: {
      margin: { l: 10, r: 12, t: 8, b: 20 },
      xaxis: { title: "Время (ч)", range: [0, 1] },
      yaxis: { title: yAxisTitle, range: [0, 10] },
      shapes: overrides.shapes ?? [],
    },
  };
}

test("extracts a terminal parenthesized unit without mistaking a label for a unit", () => {
  assert.equal(getChartUnit(chart("pressure", "Давление (бар)")), "бар");
  assert.equal(
    getChartUnit(
      chart("sensor", "Pressure (sensor 1)", {
        title: "Pressure (sensor 1)",
        traceName: "Pressure (sensor 1)",
      }),
    ),
    "",
  );
  assert.equal(
    getChartUnit(
      chart("pressure", "Pressure (sensor 1)", {
        title: "Pressure",
        traceName: "Pressure",
      }),
    ),
    "",
  );
  assert.equal(
    getChartUnit(chart("flow", "Расход (kg / (m³ · s))")),
    "kg / (m³ · s)",
  );
});

test("groups aliases of one unit on the same axis", () => {
  const result = buildOverlayChart([
    chart("p1", "P1 (bar)"),
    chart("p2", { text: "P2 (бар)" }),
  ]);

  assert.equal(result.warning, "");
  assert.equal(result.unitCount, 1);
  assert.ok(result.chart);
  assert.deepEqual(
    result.chart.traces.map((trace) => trace.yaxis),
    ["y", "y"],
  );
  assert.equal(result.chart.layout.yaxis.title, "bar");
});

test("builds independent autoranged axes and keeps enough right margin", () => {
  const injectionLine = {
    type: "line",
    x0: 1,
    x1: 1,
    y0: 0,
    y1: 1,
  };
  const result = buildOverlayChart([
    chart("pressure", "Давление (бар)", { shapes: [injectionLine] }),
    chart("temperature", "Температура (°C)", { shapes: [injectionLine] }),
  ]);

  assert.ok(result.chart);
  assert.equal(result.unitCount, 2);
  assert.deepEqual(
    result.chart.traces.map((trace) => trace.yaxis),
    ["y", "y2"],
  );
  assert.equal(result.chart.layout.yaxis.range, undefined);
  assert.equal(result.chart.layout.yaxis2.range, undefined);
  assert.equal(result.chart.layout.yaxis2.overlaying, "y");
  assert.equal(result.chart.layout.yaxis2.title, "Температура (°C)");
  assert.equal(result.chart.layout.xaxis.range, undefined);
  assert.equal(result.chart.layout.xaxis.autorange, true);
  assert.ok(result.chart.layout.margin.r >= 86);
  assert.ok(result.chart.layout.margin.t >= 52);
  assert.equal(result.chart.layout.shapes.length, 1);
});

test("rejects a third incompatible axis and keeps unitless series separate", () => {
  const rejected = buildOverlayChart([
    chart("pressure", "Давление (бар)"),
    chart("temperature", "Температура (°C)"),
    chart("amount", "Количество (моль)"),
  ]);
  assert.equal(rejected.chart, null);
  assert.equal(rejected.unitCount, 3);
  assert.match(rejected.warning, /не больше двух/);

  const unitless = buildOverlayChart([
    chart("sensor-a", "Датчик A", { title: "Датчик A" }),
    chart("sensor-b", "Датчик B", { title: "Датчик B" }),
  ]);
  assert.ok(unitless.chart);
  assert.equal(unitless.unitCount, 2);
  assert.deepEqual(
    unitless.chart.traces.map((trace) => trace.yaxis),
    ["y", "y2"],
  );
});

test("groups equivalent compound units despite spaces, multiplication glyphs, and casing", () => {
  const result = buildOverlayChart([
    chart("flow-a", "Расход A (kg/(m³·s))"),
    chart("flow-b", "Расход B (KG / (M³ * S))"),
    chart("concentration-a", "Концентрация A (моль / л)"),
    chart("concentration-b", "Концентрация B (МОЛЬ/Л)"),
  ]);

  assert.ok(result.chart);
  assert.equal(result.warning, "");
  assert.equal(result.unitCount, 2);
  assert.deepEqual(
    result.chart.traces.map((trace) => trace.yaxis),
    ["y", "y", "y2", "y2"],
  );
  assert.equal(result.chart.layout.yaxis2.overlaying, "y");
  assert.equal(result.chart.layout.yaxis.side, "left");
  assert.equal(result.chart.layout.yaxis2.side, "right");
});

test("counts only canonically different units toward the two-axis limit", () => {
  const accepted = buildOverlayChart([
    chart("flow-a", "Расход A (kg/(m³·s))"),
    chart("temperature", "Температура (°C)"),
    chart("flow-b", "Расход B (kg / (m³ · s))"),
  ]);
  assert.ok(accepted.chart);
  assert.equal(accepted.unitCount, 2);
  assert.deepEqual(
    accepted.chart.traces.map((trace) => trace.yaxis),
    ["y", "y2", "y"],
  );

  const rejected = buildOverlayChart([
    chart("flow-a", "Расход A (kg/(m³·s))"),
    chart("temperature", "Температура (°C)"),
    chart("flow-b", "Расход B (kg / (m³ · s))"),
    chart("pressure", "Давление (бар)"),
  ]);
  assert.equal(rejected.chart, null);
  assert.equal(rejected.unitCount, 3);
  assert.match(rejected.warning, /не больше двух/);
});

test("creates safe, deterministic, and unique overlay trace uids", () => {
  const traces = [
    {
      type: "scattergl",
      mode: "lines",
      name: "first",
      uid: "Давление:0",
      x: [0, 1],
      y: [1, 2],
    },
    {
      type: "scattergl",
      mode: "lines",
      name: "second",
      uid: "Давление:0",
      x: [0, 1],
      y: [2, 3],
    },
  ];
  const input = [
    chart("Давление:основное", "Давление (бар)", { traces }),
    chart("Температура газа", "Температура (°C)"),
  ];

  const first = buildOverlayChart(input);
  const second = buildOverlayChart(input);
  assert.ok(first.chart);
  assert.ok(second.chart);

  const firstUids = first.chart.traces.map((trace) => trace.uid);
  const secondUids = second.chart.traces.map((trace) => trace.uid);
  assert.deepEqual(firstUids, secondUids);
  assert.equal(new Set(firstUids).size, firstUids.length);
  for (const uid of firstUids) {
    assert.match(uid, /^[A-Za-z0-9_-]+$/);
    assert.doesNotMatch(uid, /[:\s]/u);
  }
});

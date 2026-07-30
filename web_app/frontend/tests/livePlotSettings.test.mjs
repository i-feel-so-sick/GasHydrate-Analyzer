import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      specifier === "./legacySettings" &&
      context.parentURL?.endsWith("/src/lib/livePlotSettings.ts")
    ) {
      return nextResolve("./legacySettings.ts", context);
    }
    return nextResolve(specifier, context);
  },
});

const { applyLiveDataSettings, applyLiveTraceSettings } = await import(
  "../src/lib/livePlotSettings.ts"
);

const settings = {
  line_width: 4,
  line_alpha: 0.7,
  show_markers: true,
  marker_size: 8,
  marker_style: "D",
  show_grid: false,
  grid_alpha: 0.25,
  pressure_display_unit: "МПа",
  signal_downsample_factor: 1,
};

const setup = {
  name: "test",
  pressure_unit: "бар",
  pressure_coefficient: 1,
  vessel_volume_ml: 150,
  water_volume_ml: 100,
  time_column: "Время",
  data_columns: [
    { column: "Давление", unit: "бар", required: true },
    { column: "Температура", unit: "°C", required: true },
  ],
};

function chart(id, unit, values) {
  return {
    id,
    title: id,
    description: "",
    traces: [
      {
        type: "scattergl",
        mode: "lines",
        x: values.map((_, index) => index),
        y: values,
        line: { width: 2 },
      },
    ],
    layout: { xaxis: { title: "Время (ч)" }, yaxis: { title: `${id} (${unit})` } },
  };
}

test("converts pressure display units without mutating server charts", () => {
  const pressure = chart("Давление", "бар", [10, 20]);
  const temperature = chart("Температура", "°C", [1, 2]);
  const result = applyLiveDataSettings(
    [pressure, temperature],
    { Давление: "бар", Температура: "°C" },
    setup,
    settings,
  );

  assert.deepEqual(result[0].traces[0].y, [1, 2]);
  assert.equal(result[0].layout.yaxis.title, "Давление (МПа)");
  assert.strictEqual(result[1], temperature);
  assert.deepEqual(pressure.traces[0].y, [10, 20]);
});

test("converts the solubility pressure chart and its hover units", () => {
  const pressure = {
    ...chart("pressure", "бар", [10, 20]),
    title: "Давление",
    traces: [
      {
        type: "scattergl",
        mode: "lines",
        x: [0, 1],
        y: [10, 20],
        hovertemplate:
          "<b>Давление</b><br>Значение: %{y:.4f} бар<extra></extra>",
      },
    ],
    layout: {
      xaxis: { title: "Время (ч)" },
      yaxis: { title: "Давление (бар)" },
    },
  };

  const result = applyLiveDataSettings([pressure], {}, setup, settings);

  assert.deepEqual(result[0].traces[0].y, [1, 2]);
  assert.equal(result[0].layout.yaxis.title, "Давление (МПа)");
  assert.match(result[0].traces[0].hovertemplate, /МПа/);
  assert.doesNotMatch(result[0].traces[0].hovertemplate, / бар/);
});

test("downsamples every series on one synchronized extrema-preserving index set", () => {
  const pressureValues = Array.from({ length: 101 }, () => 0);
  const temperatureValues = Array.from({ length: 101 }, () => 10);
  pressureValues[25] = 100;
  temperatureValues[75] = -100;
  const result = applyLiveDataSettings(
    [
      chart("Давление", "бар", pressureValues),
      chart("Температура", "°C", temperatureValues),
    ],
    { Давление: "бар", Температура: "°C" },
    setup,
    { ...settings, pressure_display_unit: "бар", signal_downsample_factor: 10 },
  );

  const pressureX = result[0].traces[0].x;
  const temperatureX = result[1].traces[0].x;
  assert.deepEqual(pressureX, temperatureX);
  assert.ok(pressureX.includes(25));
  assert.ok(pressureX.includes(75));
  assert.equal(pressureX[0], 0);
  assert.equal(pressureX.at(-1), 100);
  assert.ok(pressureX.length < 101);
});

test("updates line styling live while preserving semantic marker-only traces", () => {
  const line = { mode: "lines", line: { color: "#fff", width: 2 } };
  const injection = { mode: "markers", marker: { size: 11 } };
  const reference = {
    mode: "lines",
    hoverinfo: "skip",
    line: { dash: "dash", width: 2 },
  };
  const result = applyLiveTraceSettings(
    [line, injection, reference],
    settings,
  );

  assert.equal(result[0].line.width, 4);
  assert.equal(result[0].mode, "lines+markers");
  assert.deepEqual(result[0].marker, { size: 8, symbol: "diamond" });
  assert.strictEqual(result[1], injection);
  assert.equal(result[2].mode, "lines");
  assert.equal(result[2].line.width, 4);

  const hidden = applyLiveTraceSettings(result, {
    ...settings,
    show_markers: false,
  });
  assert.equal(hidden[0].mode, "lines");
  assert.strictEqual(hidden[1], injection);
});

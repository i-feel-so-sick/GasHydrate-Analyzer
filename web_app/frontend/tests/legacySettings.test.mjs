import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_LEGACY_DATA_COLUMNS,
  formatPreviewNumber,
  looksLikePressureColumn,
  normalizePressureUnit,
  validateLegacySettings,
} from "../src/lib/legacySettings.ts";

const validPlotSettings = {
  line_width: 2,
  line_alpha: 0.85,
  show_markers: false,
  marker_size: 4,
  marker_style: "o",
  show_grid: true,
  grid_alpha: 0.25,
  pressure_display_unit: "бар",
  signal_downsample_factor: 1,
};

function setup(overrides = {}) {
  return {
    name: "test",
    pressure_unit: "0.1 бар",
    pressure_coefficient: 1,
    vessel_volume_ml: 150,
    water_volume_ml: 100,
    time_column: "Время",
    data_columns: [
      { column: "Давление", unit: "бар", required: true },
      { column: "Температура", unit: "°C", required: true },
    ],
    ...overrides,
  };
}

test("legacy schema comparisons match backend case-insensitive behavior", () => {
  assert.match(
    validateLegacySettings(
      setup({
        data_columns: [
          { column: "Temp", unit: "°C", required: true },
          { column: "temp", unit: "°C", required: true },
        ],
      }),
      validPlotSettings,
    ),
    /без учёта регистра/,
  );
  assert.match(
    validateLegacySettings(
      setup({
        time_column: "TIME",
        data_columns: [{ column: "time", unit: "ч", required: true }],
      }),
      validPlotSettings,
    ),
    /времени нельзя/,
  );
});

test("legacy schema enforces the backend 256-column limit", () => {
  const data_columns = Array.from(
    { length: MAX_LEGACY_DATA_COLUMNS + 1 },
    (_, index) => ({ column: `value-${index}`, unit: "", required: true }),
  );
  assert.match(
    validateLegacySettings(setup({ data_columns }), validPlotSettings),
    /не больше 256/,
  );
});

test("pressure-like columns reject unknown units and accept backend aliases", () => {
  assert.equal(looksLikePressureColumn("Газовое давление"), true);
  assert.equal(looksLikePressureColumn("PRESSURE sensor"), true);
  assert.equal(normalizePressureUnit("MPa"), "МПа");
  assert.match(
    validateLegacySettings(
      setup({
        data_columns: [
          { column: "Pressure", unit: "kg", required: true },
        ],
      }),
      validPlotSettings,
    ),
    /Неизвестная единица давления/,
  );
});

test("preview formatting preserves small values instead of rounding to zero", () => {
  assert.equal(formatPreviewNumber(0.00001), "0.00001");
  assert.equal(formatPreviewNumber(-0.00001), "-0.00001");
  assert.equal(formatPreviewNumber(1e-9), "1e-9");
  assert.equal(formatPreviewNumber(-0), "0");
  assert.equal(formatPreviewNumber(Number.NaN), "—");
});

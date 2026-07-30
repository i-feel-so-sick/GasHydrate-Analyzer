import {
  caseFoldColumnName,
  looksLikePressureColumn,
  normalizePressureUnit,
} from "./legacySettings";
import type {
  ChartVisualSettings,
  ChartVisualSettingsOverrides,
  ChartSpec,
  PlotSettingsPayload,
  SetupPayload,
} from "./types";

const PRESSURE_UNIT_TO_PA: Readonly<Record<string, number>> = {
  "0.1 бар": 10_000,
  бар: 100_000,
  кПа: 1_000,
  МПа: 1_000_000,
  Па: 1,
  атм: 101_325,
  psi: 6_894.757293168,
  "мм рт. ст.": 133.322387415,
};

const PLOTLY_MARKER_SYMBOLS: Readonly<Record<string, string>> = {
  o: "circle",
  s: "square",
  "^": "triangle-up",
  D: "diamond",
  v: "triangle-down",
  "<": "triangle-left",
  ">": "triangle-right",
  p: "pentagon",
  h: "hexagon",
  "*": "star",
};

function configuredPressureUnit(column: string, setup: SetupPayload): string {
  const columnKey = caseFoldColumnName(column);
  const configured = setup.data_columns.find(
    (item) => caseFoldColumnName(item.column) === columnKey,
  );
  return (
    normalizePressureUnit(configured?.unit) ||
    normalizePressureUnit(setup.pressure_unit)
  );
}

function requestedPressureUnit(
  column: string,
  setup: SetupPayload,
  settings: PlotSettingsPayload,
): string {
  if (settings.pressure_display_unit.trim().toLowerCase() === "setup") {
    return configuredPressureUnit(column, setup);
  }
  return normalizePressureUnit(settings.pressure_display_unit);
}

function convertPressureValue(
  value: unknown,
  sourceUnit: string,
  targetUnit: string,
): unknown {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return value;
  return (
    (numeric * PRESSURE_UNIT_TO_PA[sourceUnit]) /
    PRESSURE_UNIT_TO_PA[targetUnit]
  );
}

function axisTitleWithUnit(
  title: unknown,
  fallbackLabel: string,
  unit: string,
): unknown {
  const text = `${fallbackLabel} (${unit})`;
  if (title && typeof title === "object" && !Array.isArray(title)) {
    return { ...(title as Record<string, unknown>), text };
  }
  return text;
}

function axisTitleText(title: unknown): string {
  if (typeof title === "string") return title;
  if (title && typeof title === "object" && !Array.isArray(title)) {
    const text = (title as Record<string, unknown>).text;
    return typeof text === "string" ? text : "";
  }
  return "";
}

function terminalAxisUnit(title: unknown): string {
  const match = axisTitleText(title).match(/\(([^()]*)\)\s*$/u);
  return match?.[1]?.trim() ?? "";
}

function replaceHoverUnit(
  hovertemplate: unknown,
  sourceLabel: string,
  targetUnit: string,
): unknown {
  if (typeof hovertemplate !== "string" || !sourceLabel) {
    return hovertemplate;
  }
  return hovertemplate.split(sourceLabel).join(targetUnit);
}

function applyPressureDisplayUnit(
  charts: ChartSpec[],
  units: Record<string, string>,
  setup: SetupPayload,
  settings: PlotSettingsPayload,
): ChartSpec[] {
  let changed = false;
  const converted = charts.map((chart) => {
    const configuredSourceLabel = String(units[chart.id] ?? "").trim();
    const axisSourceLabel = terminalAxisUnit(chart.layout.yaxis?.title);
    const sourceLabel = configuredSourceLabel || axisSourceLabel;
    const sourceUnit = normalizePressureUnit(sourceLabel);
    if (!sourceUnit && !looksLikePressureColumn(chart.id)) return chart;

    const targetUnit = requestedPressureUnit(chart.id, setup, settings);
    if (
      !sourceUnit ||
      !targetUnit ||
      !PRESSURE_UNIT_TO_PA[sourceUnit] ||
      !PRESSURE_UNIT_TO_PA[targetUnit] ||
      sourceUnit === targetUnit
    ) {
      return chart;
    }

    changed = true;
    return {
      ...chart,
      traces: chart.traces.map((trace) => ({
        ...trace,
        y: Array.isArray(trace.y)
          ? trace.y.map((value: unknown) =>
              convertPressureValue(value, sourceUnit, targetUnit),
            )
          : trace.y,
        hovertemplate: replaceHoverUnit(
          trace.hovertemplate,
          sourceLabel,
          targetUnit,
        ),
      })),
      layout: {
        ...chart.layout,
        yaxis: {
          ...(chart.layout.yaxis ?? {}),
          title: axisTitleWithUnit(
            chart.layout.yaxis?.title,
            chart.title || chart.id,
            targetUnit,
          ),
        },
      },
    };
  });
  return changed ? converted : charts;
}

function extremaIndices(charts: ChartSpec[], factor: number): number[] | null {
  if (factor <= 1) return null;

  const traces = charts.flatMap((chart) => chart.traces);
  const firstTrace = traces.find(
    (trace) => Array.isArray(trace.x) && Array.isArray(trace.y),
  );
  if (!firstTrace) return null;

  const sourceSize = firstTrace.x.length;
  if (sourceSize <= 2) return null;
  const alignedSeries = traces
    .filter(
      (trace) =>
        Array.isArray(trace.x) &&
        Array.isArray(trace.y) &&
        trace.x.length === sourceSize &&
        trace.y.length === sourceSize,
    )
    .map((trace) => trace.y as unknown[]);
  if (alignedSeries.length === 0) return null;

  const minimumBudget = 2 + 2 * alignedSeries.length;
  const targetPoints = Math.max(
    minimumBudget,
    Math.ceil(sourceSize / Math.max(1, Math.trunc(factor))),
  );
  if (targetPoints >= sourceSize) return null;

  const bucketCount = Math.max(
    1,
    Math.floor((targetPoints - 2) / (2 * alignedSeries.length)),
  );
  const interiorSize = sourceSize - 2;
  const selected = new Set<number>([0, sourceSize - 1]);

  for (let bucket = 0; bucket < bucketCount; bucket += 1) {
    const start = 1 + Math.floor((bucket * interiorSize) / bucketCount);
    const stop =
      1 + Math.floor(((bucket + 1) * interiorSize) / bucketCount);
    if (stop <= start) continue;

    for (const values of alignedSeries) {
      let minimum = start;
      let maximum = start;
      for (let index = start + 1; index < stop; index += 1) {
        if (Number(values[index]) < Number(values[minimum])) minimum = index;
        if (Number(values[index]) > Number(values[maximum])) maximum = index;
      }
      selected.add(minimum);
      selected.add(maximum);
    }
  }

  return [...selected].sort((left, right) => left - right);
}

function selectValues(values: unknown, indices: number[], sourceSize: number) {
  if (!Array.isArray(values) || values.length !== sourceSize) return values;
  return indices.map((index) => values[index]);
}

function applySignalDownsampling(
  charts: ChartSpec[],
  factor: number,
): ChartSpec[] {
  const indices = extremaIndices(charts, factor);
  if (!indices) return charts;

  const sourceSize = charts
    .flatMap((chart) => chart.traces)
    .find((trace) => Array.isArray(trace.x) && Array.isArray(trace.y))!.x.length;

  return charts.map((chart) => ({
    ...chart,
    traces: chart.traces.map((trace) => ({
      ...trace,
      x: selectValues(trace.x, indices, sourceSize),
      y: selectValues(trace.y, indices, sourceSize),
      customdata: selectValues(trace.customdata, indices, sourceSize),
      text: selectValues(trace.text, indices, sourceSize),
      hovertext: selectValues(trace.hovertext, indices, sourceSize),
    })),
  }));
}

/**
 * Derive display-only chart data from the immutable server result.
 * Every change is reversible because the original response is never mutated.
 */
export function applyLiveDataSettings(
  charts: ChartSpec[],
  units: Record<string, string>,
  setup: SetupPayload,
  settings: PlotSettingsPayload,
): ChartSpec[] {
  const converted = applyPressureDisplayUnit(charts, units, setup, settings);
  return applySignalDownsampling(
    converted,
    settings.signal_downsample_factor,
  );
}

function modeWithMarkers(mode: unknown, showMarkers: boolean): string {
  const parts =
    typeof mode === "string" && mode.length > 0 ? mode.split("+") : ["lines"];
  const withoutMarkers = parts.filter((part) => part !== "markers");
  if (!showMarkers) return withoutMarkers.join("+");
  const linesIndex = withoutMarkers.indexOf("lines");
  withoutMarkers.splice(linesIndex + 1, 0, "markers");
  return withoutMarkers.join("+");
}

/** Apply lightweight visual settings to themed Plotly traces. */
export function applyLiveTraceSettings(
  traces: any[],
  settings: PlotSettingsPayload | undefined,
  settingsByChartId?: ChartVisualSettingsOverrides,
  fallbackChartId?: string,
): any[] {
  if (!settings) return traces;

  return traces.map((trace) => {
    const mode = typeof trace.mode === "string" ? trace.mode : "";
    const hasLines = mode.split("+").includes("lines") || (!mode && trace.line);
    if (!hasLines) return trace;

    const chartId =
      typeof trace.legendgroup === "string" && trace.legendgroup.length > 0
        ? trace.legendgroup
        : fallbackChartId;
    const effectiveSettings: ChartVisualSettings = {
      line_width: settings.line_width,
      line_alpha: settings.line_alpha,
      show_markers: settings.show_markers,
      marker_size: settings.marker_size,
      marker_style: settings.marker_style,
      ...(chartId ? settingsByChartId?.[chartId] : undefined),
    };
    const markerSymbol =
      PLOTLY_MARKER_SYMBOLS[effectiveSettings.marker_style] ?? "circle";
    const next = {
      ...trace,
      line: { ...(trace.line ?? {}), width: effectiveSettings.line_width },
      opacity: effectiveSettings.line_alpha,
    };
    if (trace.hoverinfo === "skip") return next;

    next.mode = modeWithMarkers(trace.mode, effectiveSettings.show_markers);
    if (effectiveSettings.show_markers) {
      next.marker = {
        ...(trace.marker ?? {}),
        size: effectiveSettings.marker_size,
        symbol: markerSymbol,
      };
    }
    return next;
  });
}

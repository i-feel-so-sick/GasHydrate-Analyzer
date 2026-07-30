import type { ChartSpec } from "./lib/types";
import { makePlotlyTraceUid } from "./lib/plotlyUid";

const MAX_OVERLAY_UNITS = 2;
const UNITLESS_KEY = "__unitless__";

function finiteMargin(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

type AxisGroup = {
  key: string;
  unit: string;
  title: string;
  axisRef: "y" | "y2";
  layoutKey: "yaxis" | "yaxis2";
  sourceLayout: Record<string, any>;
};

export type OverlayChartResult = {
  chart: ChartSpec | null;
  warning: string;
  unitCount: number;
};

export function getChartUnit(chart: ChartSpec): string {
  const title = chart.layout?.yaxis?.title;
  const text = axisTitleText(title);
  if (!text) return "";

  const labels = [
    chart.title,
    ...chart.traces.map((trace) =>
      typeof trace?.name === "string" ? trace.name : "",
    ),
  ]
    .map((label) => label.trim())
    .filter(Boolean);

  // A unitless column name may itself end in parentheses (for example,
  // "Pressure (sensor 1)").  Do not mistake that suffix for a unit when the
  // complete axis title is already the chart/trace label.
  if (labels.includes(text)) return "";

  const candidate = terminalParenthesizedValue(text);
  return looksLikeUnit(candidate) ? candidate : "";
}

export function buildOverlayChart(charts: ChartSpec[]): OverlayChartResult {
  const axisGroups = collectAxisGroups(charts);
  if (axisGroups.length > MAX_OVERLAY_UNITS) {
    return {
      chart: null,
      warning: "В одном наложении можно использовать не больше двух разных единиц.",
      unitCount: axisGroups.length,
    };
  }

  if (charts.length < 2) {
    return {
      chart: null,
      warning: "",
      unitCount: axisGroups.length,
    };
  }

  const axisByKey = new Map(axisGroups.map((axis) => [axis.key, axis]));
  const traces = charts.flatMap((chart, chartIndex) => {
    const axis = axisByKey.get(axisKey(chart)) ?? axisGroups[0];
    return chart.traces.map((trace, traceIndex) => {
      const name = readableTraceName(chart, trace);
      return {
        ...trace,
        name,
        legendgroup: chart.id,
        yaxis: axis.axisRef,
        opacity: trace.opacity ?? 0.9,
        line: {
          ...trace.line,
          width: trace.line?.width ?? 2,
        },
        marker: trace.marker
          ? {
              ...trace.marker,
              size: trace.marker.size ?? 5,
            }
          : trace.marker,
        uid: makePlotlyTraceUid(
          "overlay",
          chart.id,
          chartIndex,
          trace.uid ?? "",
          traceIndex,
        ),
      };
    });
  });

  const baseLayout = charts[0]?.layout ?? {};
  const { range: _xRange, autorange: _xAutorange, ...baseXAxis } =
    baseLayout.xaxis ?? {};
  const shapes = dedupeShapes(charts);
  const layout: Record<string, any> = {
    ...baseLayout,
    title: {
      text: "Наложение графиков",
      x: 0.03,
      font: { size: 18 },
    },
    hovermode: "x unified",
    margin: {
      ...(baseLayout.margin ?? {}),
      l: Math.max(finiteMargin(baseLayout.margin?.l, 64), 70),
      r:
        axisGroups.length > 1
          ? Math.max(finiteMargin(baseLayout.margin?.r, 24), 86)
          : Math.max(finiteMargin(baseLayout.margin?.r, 24), 28),
      t: Math.max(finiteMargin(baseLayout.margin?.t, 52), 52),
      b: Math.max(finiteMargin(baseLayout.margin?.b, 52), 52),
    },
    xaxis: {
      ...baseXAxis,
      title: axisTitleText(baseLayout.xaxis?.title) || "Время (ч)",
      autorange: true,
    },
    legend: {
      ...(baseLayout.legend ?? {}),
      orientation: "h",
      yanchor: "bottom",
      y: 1.02,
      xanchor: "right",
      x: 1,
    },
    shapes,
  };

  for (const axis of axisGroups) {
    const {
      range: _range,
      autorange: _autorange,
      ...sourceAxisLayout
    } = axis.sourceLayout;
    layout[axis.layoutKey] = {
      ...sourceAxisLayout,
      title: axis.title,
      side: axis.axisRef === "y2" ? "right" : "left",
      anchor: "x",
      overlaying: axis.axisRef === "y2" ? "y" : undefined,
      showgrid:
        axis.axisRef === "y"
          ? (sourceAxisLayout.showgrid ?? true)
          : false,
      zeroline: false,
      autorange: true,
      automargin: false,
    };
  }

  return {
    chart: {
      id: `overlay:${charts.map((chart) => chart.id).join("+")}`,
      title: "Наложение",
      description: "Несколько временных рядов на одной оси времени.",
      traces,
      layout,
      role: null,
    },
    warning: "",
    unitCount: axisGroups.length,
  };
}

function collectAxisGroups(charts: ChartSpec[]): AxisGroup[] {
  const groups: AxisGroup[] = [];
  for (const chart of charts) {
    const unit = getChartUnit(chart);
    const key = axisKey(chart);
    const existing = groups.find((group) => group.key === key);
    if (existing) {
      // Several different signals sharing a scale should not leave the axis
      // labelled as if it belonged only to the first selected chart.
      if (existing.unit) existing.title = existing.unit;
      continue;
    }
    const sourceLayout = chart.layout?.yaxis ?? {};
    const sourceTitle = axisTitleText(sourceLayout.title);
    groups.push({
      key,
      unit,
      title: sourceTitle || unit || chart.title || "Значение",
      axisRef: groups.length === 0 ? "y" : "y2",
      layoutKey: groups.length === 0 ? "yaxis" : "yaxis2",
      sourceLayout,
    });
  }
  return groups;
}

function axisTitleText(title: unknown): string {
  if (typeof title === "string") return title.trim();
  if (title && typeof title === "object" && "text" in title) {
    const text = (title as { text?: unknown }).text;
    return typeof text === "string" ? text.trim() : "";
  }
  return "";
}

function terminalParenthesizedValue(text: string): string {
  if (!text.endsWith(")")) return "";

  let depth = 0;
  for (let index = text.length - 1; index >= 0; index -= 1) {
    const character = text[index];
    if (character === ")") {
      depth += 1;
      continue;
    }
    if (character !== "(") continue;

    depth -= 1;
    if (depth < 0) return "";
    if (depth === 0) {
      if (index > 0 && !/\s/u.test(text[index - 1])) return "";
      return text.slice(index + 1, -1).trim();
    }
  }

  return "";
}

function readableTraceName(chart: ChartSpec, trace: any): string {
  const traceName = typeof trace.name === "string" ? trace.name.trim() : "";
  if (!traceName || traceName === chart.title) return chart.title;
  return `${chart.title} — ${traceName}`;
}

function axisKey(chart: ChartSpec): string {
  const unit = getChartUnit(chart);
  // Unknown units must not silently put unrelated physical quantities on one
  // scale.  Treat each unitless chart as its own axis group.
  return unit ? `unit:${normalizeUnit(unit)}` : `${UNITLESS_KEY}:${chart.id}`;
}

function normalizeUnit(unit: string): string {
  const normalized = normalizeUnitSyntax(unit);
  return UNIT_ALIASES.get(normalized) ?? normalized;
}

function looksLikeUnit(candidate: string): boolean {
  if (!candidate || candidate.length > 64) return false;
  const normalized = normalizeUnitSyntax(candidate);

  if (
    /^(?:sensor|датчик|channel|канал|series|серия|raw|исходн|source|источник|average|средн|value|значение)(?:[\s._#():-]|\d|$)/iu.test(
      normalized,
    )
  ) {
    return false;
  }

  if (UNIT_ALIASES.has(normalized) || KNOWN_MULTIWORD_UNITS.has(normalized)) {
    return true;
  }

  if (normalized.includes(" ")) return false;
  if (!hasBalancedParentheses(normalized)) return false;
  if (/\(\)|^[\/·^)]|[\/·^(]$/u.test(normalized)) return false;
  if (/[\/·]{2}/u.test(normalized)) {
    return false;
  }

  // Most scientific unit symbols and compact names do not contain spaces:
  // °C, kPa, mol/L, kg/(m³·s), %, pH, rpm. Conservatively reject prose-like
  // parenthesized suffixes instead of silently sharing an incompatible axis.
  return /^[\p{L}\p{N}%‰°µμΩ./·^+_−()-]+$/u.test(normalized);
}

const SUPERSCRIPT_CHARACTERS: Record<string, string> = {
  "⁰": "0",
  "¹": "1",
  "²": "2",
  "³": "3",
  "⁴": "4",
  "⁵": "5",
  "⁶": "6",
  "⁷": "7",
  "⁸": "8",
  "⁹": "9",
  "⁺": "+",
  "⁻": "-",
};

const UNIT_ALIASES = new Map<string, string>(Object.entries({
  bar: "бар",
  bars: "бар",
  "0.1 bar": "0.1 бар",
  "0,1 bar": "0.1 бар",
  "0,1 бар": "0.1 бар",
  "°с": "°c",
  "deg c": "°c",
  celsius: "°c",
  "°ф": "°f",
  "deg f": "°f",
  fahrenheit: "°f",
  kelvin: "k",
  kpa: "кпа",
  mpa: "мпа",
  pa: "па",
  atm: "атм",
  mol: "моль",
  "mm hg": "мм рт. ст.",
  mmhg: "мм рт. ст.",
  torr: "мм рт. ст.",
}));

const KNOWN_MULTIWORD_UNITS = new Set([
  "0.1 бар",
  "0,1 бар",
  "0.1 bar",
  "0,1 bar",
  "мм рт. ст.",
  "mm hg",
  "deg c",
  "deg f",
]);

function normalizeUnitSyntax(unit: string): string {
  const explicitExponents = unit.replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+/gu, (value) =>
    `^${[...value].map((character) => SUPERSCRIPT_CHARACTERS[character]).join("")}`,
  );

  return explicitExponents
    .normalize("NFKC")
    .trim()
    .toLocaleLowerCase("ru-RU")
    .replace(/µ/g, "μ")
    .replace(/[×⋅∙*]/g, "·")
    .replace(/[⁄∕]/g, "/")
    .replace(/\s+/g, " ")
    .replace(/\s*([\/·^()])\s*/g, "$1");
}

function hasBalancedParentheses(value: string): boolean {
  let depth = 0;
  for (const character of value) {
    if (character === "(") depth += 1;
    if (character === ")") depth -= 1;
    if (depth < 0) return false;
  }
  return depth === 0;
}

function dedupeShapes(charts: ChartSpec[]): any[] {
  const seen = new Set<string>();
  const shapes: any[] = [];
  for (const chart of charts) {
    for (const shape of chart.layout?.shapes ?? []) {
      const key = JSON.stringify(shape);
      if (seen.has(key)) continue;
      seen.add(key);
      shapes.push(shape);
    }
  }
  return shapes;
}

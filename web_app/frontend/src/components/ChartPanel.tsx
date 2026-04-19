import { memo, useCallback, useMemo } from "react";
import Plot from "react-plotly.js";
import type { ChartSpec, Markers, PickingMode } from "../lib/types";
import { plotlyThemes, type Theme } from "../lib/theme";

type Props = {
  chart: ChartSpec;
  theme: Theme;
  markers?: Markers;
  pickingMode?: PickingMode;
  timestampsIso?: string[];
  hours?: number[];
  onPick?: (timestampIso: string) => void;
};

const plotConfig = {
  responsive: true,
  scrollZoom: true,
  displaylogo: false,
  doubleClick: "reset+autosize" as const,
  modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"] as any,
  toImageButtonOptions: {
    format: "png" as const,
    filename: "thermoviz-chart",
    scale: 2,
  },
};

/**
 * Snap an arbitrary x (hours-axis value) to the nearest dataset row index.
 * Returns the row index, or ``null`` when no dataset is available.
 */
function snapHourToIndex(xValue: unknown, hours: number[]): number | null {
  if (!hours.length) return null;
  const x = typeof xValue === "number" ? xValue : Number(xValue);
  if (!Number.isFinite(x)) return null;

  let lo = 0;
  let hi = hours.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (hours[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0 && Math.abs(hours[lo - 1] - x) <= Math.abs(hours[lo] - x)) {
    lo -= 1;
  }
  return lo;
}

/** Build vertical-line shapes for marker timestamps, themed per mode. */
function buildMarkerShapes(
  markers: Markers | undefined,
  timestampsIso: string[] | undefined,
  hours: number[] | undefined,
  tokens: ReturnType<typeof getTokens>,
): any[] {
  if (!markers || !timestampsIso || !hours || timestampsIso.length === 0) {
    return [];
  }
  const shapes: any[] = [];

  function pushShape(iso: string, color: string) {
    const idx = timestampsIso!.indexOf(iso);
    if (idx < 0 || idx >= hours!.length) return;
    const x = hours![idx];
    shapes.push({
      type: "line",
      xref: "x",
      yref: "paper",
      x0: x,
      x1: x,
      y0: 0,
      y1: 1,
      line: { color, width: 1.6, dash: "solid" },
      layer: "above",
    });
  }

  if (markers.ini) pushShape(markers.ini, tokens.markerIni);
  if (markers.fin) pushShape(markers.fin, tokens.markerFin);
  return shapes;
}

function getTokens(theme: Theme) {
  const base = plotlyThemes[theme];
  return {
    ...base,
    markerIni: theme === "dark" ? "#34d399" : "#16a34a",
    markerFin: theme === "dark" ? "#fbbf24" : "#d97706",
  };
}

/** Merge server layout with current theme tokens + marker/picking overlays. */
function buildThemedLayout(
  chart: ChartSpec,
  theme: Theme,
  markers: Markers | undefined,
  timestampsIso: string[] | undefined,
  hours: number[] | undefined,
  picking: boolean,
): Record<string, any> {
  const tokens = getTokens(theme);
  const serverLayout = chart.layout ?? {};
  const { title: _ignored, ...restLayout } = serverLayout;

  const baseShapes = (restLayout.shapes ?? []).map((shape: any) => {
    const isDotted = shape?.line?.dash === "dot";
    return isDotted
      ? { ...shape, line: { ...shape.line, color: tokens.injectionLine } }
      : shape;
  });

  return {
    ...restLayout,
    paper_bgcolor: tokens.paper,
    plot_bgcolor: tokens.plot,
    font: { color: tokens.textMuted, family: "Inter, system-ui, sans-serif", size: 12 },
    hovermode: "x unified",
    dragmode: picking ? false : "pan",
    margin: { t: 24, r: 24, b: 52, l: 64 },
    hoverlabel: {
      bgcolor: tokens.hoverBg,
      bordercolor: tokens.hoverBorder,
      font: { color: tokens.hoverText, family: "Inter, system-ui, sans-serif", size: 12 },
    },
    xaxis: {
      ...(restLayout.xaxis ?? {}),
      gridcolor: tokens.grid,
      linecolor: tokens.axis,
      tickcolor: tokens.axis,
      zerolinecolor: tokens.axis,
      color: tokens.textMuted,
      title: {
        ...(restLayout.xaxis?.title ?? {}),
        font: { color: tokens.textMuted, size: 12 },
      },
      showspikes: true,
      spikemode: "across",
      spikecolor: tokens.spike,
      spikethickness: 1,
      spikedash: "dot",
    },
    yaxis: {
      ...(restLayout.yaxis ?? {}),
      gridcolor: tokens.grid,
      linecolor: tokens.axis,
      tickcolor: tokens.axis,
      zerolinecolor: tokens.axis,
      color: tokens.textMuted,
      title: {
        ...(restLayout.yaxis?.title ?? {}),
        font: { color: tokens.textMuted, size: 12 },
      },
    },
    legend: {
      ...(restLayout.legend ?? {}),
      bgcolor: tokens.legendBg,
      bordercolor: tokens.legendBorder,
      borderwidth: 1,
      font: { color: tokens.text, size: 11 },
    },
    shapes: [
      ...baseShapes,
      ...buildMarkerShapes(markers, timestampsIso, hours, tokens),
    ],
    autosize: true,
  };
}

/** Apply theme colours to each trace. */
function buildThemedTraces(chart: ChartSpec, theme: Theme): any[] {
  const tokens = plotlyThemes[theme];

  return chart.traces.map((trace, index) => {
    const t: any = { ...trace };
    const paletteColor = tokens.palette[index % tokens.palette.length];
    let effectiveColor = paletteColor;

    if (chart.id === "pressure" && trace.mode?.includes("markers") && !trace.mode?.includes("lines")) {
      t.marker = {
        ...t.marker,
        color: tokens.injectionMarker,
        line: { ...t.marker?.line, color: tokens.injectionMarkerEdge, width: 1.5 },
      };
      return t;
    }

    if (chart.id === "pressure") {
      effectiveColor = tokens.accumulationLine;
    } else if (chart.id === "accumulation") {
      effectiveColor = tokens.accumulationLine;
      t.fillcolor = tokens.accumulationFill;
    } else if (chart.id === "saturation") {
      const isRef = trace.line?.dash === "dash";
      effectiveColor = isRef ? tokens.saturationRef : tokens.saturationLine;
      if (!isRef) t.fillcolor = tokens.saturationFill;
    }

    if (t.line || trace.mode?.includes("lines") || !trace.mode) {
      t.line = { ...t.line, color: effectiveColor };
    }
    if (trace.mode?.includes("markers") && t.marker) {
      t.marker = { ...t.marker, color: effectiveColor };
    }

    return t;
  });
}

function ChartPanelImpl({
  chart,
  theme,
  markers,
  pickingMode,
  timestampsIso,
  hours,
  onPick,
}: Props) {
  const picking = pickingMode !== null && pickingMode !== undefined;
  const layout = useMemo(
    () =>
      buildThemedLayout(chart, theme, markers, timestampsIso, hours, picking),
    [chart, theme, markers, timestampsIso, hours, picking],
  );
  const traces = useMemo(() => buildThemedTraces(chart, theme), [chart, theme]);

  const handleClick = useCallback(
    (event: any) => {
      if (!picking || !onPick) return;
      const point = event?.points?.[0];
      if (!point) return;
      // Prefer the customdata ISO attached to the exact clicked sample.
      const fromCustom =
        typeof point.customdata === "string" ? point.customdata : null;
      if (fromCustom) {
        onPick(fromCustom);
        return;
      }
      // Fallback: snap by hour value if customdata is missing.
      const idx = snapHourToIndex(point.x, hours ?? []);
      if (idx === null) return;
      const iso = timestampsIso?.[idx];
      if (iso) onPick(iso);
    },
    [picking, onPick, hours, timestampsIso],
  );

  return (
    <div className={`chart-panel${picking ? " chart-panel--picking" : ""}`}>
      <div className="chart-panel__inner">
        <Plot
          data={traces}
          layout={layout}
          config={plotConfig}
          style={{ width: "100%", height: "100%" }}
          useResizeHandler
          onClick={handleClick}
        />
      </div>
    </div>
  );
}

export const ChartPanel = memo(ChartPanelImpl);

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import createPlotlyComponent from "react-plotly.js/factory";
import Plotly from "plotly.js/dist/plotly-gl2d.min.js";
import { applyLiveTraceSettings } from "../lib/livePlotSettings";
import type {
  ChartVisualSettingsOverrides,
  ChartSpec,
  Markers,
  PickingMode,
  PlotSettingsPayload,
} from "../lib/types";
import { plotlyThemes, type Theme } from "../lib/theme";
import { makePlotlyTraceUid } from "../lib/plotlyUid";
import { nearestHourIndex } from "../picking";

const BasePlot = createPlotlyComponent(Plotly) as any;

/**
 * react-plotly purges its GraphDiv synchronously on unmount, even when a
 * Plotly.react call is still resolving. Keep cleanup behind both queues so GL
 * resources cannot be destroyed in the middle of an update. The request token
 * also cancels React Strict Mode's simulated unmount when the instance mounts
 * again immediately.
 */
class QueueSafePlot extends BasePlot {
  private purgeRequest = 0;

  // react-plotly normally forwards every plotly_relayouting event to
  // onUpdate. A trackpad/wheel zoom can emit dozens per frame; ChartPanel only
  // needs onUpdate after the component's own Plotly.react has completed.
  attachUpdateEvents() {}

  removeUpdateEvents() {}

  componentDidMount() {
    this.purgeRequest += 1;
    super.componentDidMount();
  }

  componentWillUnmount() {
    this.unmounting = true;
    const request = this.purgeRequest + 1;
    this.purgeRequest = request;
    const graphDiv = this.el;

    this.figureCallback(this.props.onPurge);
    if (this.resizeHandler && typeof window !== "undefined") {
      window.removeEventListener("resize", this.resizeHandler);
      this.resizeHandler = null;
    }
    this.removeUpdateEvents();

    let liveQueue: Promise<unknown> = Promise.resolve();
    try {
      liveQueue = Promise.resolve(this.props.purgeBarrier?.()).catch(
        () => undefined,
      );
    } catch {
      liveQueue = Promise.resolve();
    }
    const internalQueue = Promise.resolve(this.p).catch(() => undefined);

    void Promise.all([internalQueue, liveQueue]).then(() => {
      if (
        !graphDiv ||
        !this.unmounting ||
        this.purgeRequest !== request
      ) {
        return;
      }
      try {
        Plotly.purge(graphDiv);
      } catch (error) {
        console.warn("Failed to purge Plotly chart", error);
      }
    });
  }
}

const Plot = QueueSafePlot;

type Props = {
  chart: ChartSpec;
  theme: Theme;
  markers?: Markers;
  pickingMode?: PickingMode;
  timestampsIso?: string[];
  hours?: number[];
  viewRevision?: string | number;
  uiRevision?: string | number;
  plotSettings?: PlotSettingsPayload;
  traceSettingsByChartId?: ChartVisualSettingsOverrides;
  onPick?: (timestampIso: string) => void;
};

const plotConfig = {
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
  const x = typeof xValue === "number" ? xValue : Number(xValue);
  if (!Number.isFinite(x)) return null;
  return nearestHourIndex(x, hours);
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

function buildAxisTitle(title: unknown, tokens: ReturnType<typeof getTokens>) {
  const base =
    title && typeof title === "object" && !Array.isArray(title)
      ? { ...(title as Record<string, any>) }
      : {};
  if (typeof title === "string") {
    base.text = title;
  }
  return {
    ...base,
    font: {
      ...(base.font ?? {}),
      color: tokens.textMuted,
      size: base.font?.size ?? 12,
    },
  };
}

function buildThemedYAxes(
  restLayout: Record<string, any>,
  tokens: ReturnType<typeof getTokens>,
): Record<string, any> {
  const yAxisKeys = new Set(
    Object.keys(restLayout).filter((key) => /^yaxis\d*$/.test(key)),
  );
  yAxisKeys.add("yaxis");

  const axes: Record<string, any> = {};
  for (const key of yAxisKeys) {
    const axis = restLayout[key] ?? {};
    axes[key] = {
      ...axis,
      gridcolor: tokens.grid,
      linecolor: tokens.axis,
      tickcolor: tokens.axis,
      zerolinecolor: tokens.axis,
      color: tokens.textMuted,
      title: buildAxisTitle(axis.title, tokens),
      // Fixed margins prevent Plotly's auto-margin redraw loop from fighting
      // continuous scattergl zoom updates.
      automargin: false,
    };
  }
  return axes;
}

function finiteMargin(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function buildMargin(layout: Record<string, any>): Record<string, any> {
  const margin = layout.margin ?? {};
  return {
    ...margin,
    autoexpand: false,
    t: Math.max(finiteMargin(margin.t, 24), 24),
    r: Math.max(finiteMargin(margin.r, 24), 24),
    b: Math.max(finiteMargin(margin.b, 52), 52),
    l: Math.max(finiteMargin(margin.l, 64), 64),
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
  uiRevision: string | number | undefined,
  dataRevision: string,
  figureRevision: string,
): Record<string, any> {
  const tokens = getTokens(theme);
  const serverLayout = chart.layout ?? {};
  const { title: _ignored, ...restLayout } = serverLayout;
  const themedYAxes = buildThemedYAxes(restLayout, tokens);
  const layoutMeta =
    restLayout.meta &&
    typeof restLayout.meta === "object" &&
    !Array.isArray(restLayout.meta)
      ? restLayout.meta
      : {};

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
    margin: buildMargin(restLayout),
    datarevision: dataRevision,
    uirevision: uiRevision ?? chart.id,
    meta: {
      ...layoutMeta,
      thermovizFigureRevision: figureRevision,
    },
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
      title: buildAxisTitle(restLayout.xaxis?.title, tokens),
      showspikes: true,
      spikemode: "across",
      spikecolor: tokens.spike,
      spikethickness: 1,
      spikedash: "dot",
      automargin: false,
    },
    ...themedYAxes,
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
function buildThemedTraces(
  chart: ChartSpec,
  theme: Theme,
): any[] {
  const tokens = plotlyThemes[theme];
  const isOverlay = chart.id.startsWith("overlay:");
  const usedPaletteIndexes = new Set<number>();
  const paletteIndexByTrace = new Map<string, number>();

  return chart.traces.map((trace, index) => {
    const t: any = { ...trace };
    const sourceChartId =
      isOverlay && typeof trace.legendgroup === "string"
        ? trace.legendgroup
        : chart.id;
    t.uid = makePlotlyTraceUid(sourceChartId, trace.uid ?? "trace", index);

    if (
      sourceChartId === "pressure" &&
      trace.mode?.includes("markers") &&
      !trace.mode?.includes("lines")
    ) {
      t.marker = {
        ...t.marker,
        color: tokens.injectionMarker,
        line: { ...t.marker?.line, color: tokens.injectionMarkerEdge, width: 1.5 },
      };
      return t;
    }

    const traceKey = `${sourceChartId}:${
      typeof trace.name === "string" ? trace.name : index
    }`;
    const paletteIndex = isOverlay
      ? uniquePaletteIndex(
          traceKey,
          tokens.palette.length,
          usedPaletteIndexes,
          paletteIndexByTrace,
        )
      : index % tokens.palette.length;
    const paletteColor = tokens.palette[paletteIndex];
    let effectiveColor = paletteColor;

    if (!isOverlay && sourceChartId === "pressure") {
      effectiveColor = tokens.accumulationLine;
    } else if (!isOverlay && sourceChartId === "accumulation") {
      effectiveColor = tokens.accumulationLine;
      t.fillcolor = tokens.accumulationFill;
    } else if (!isOverlay && sourceChartId === "saturation") {
      const isRef = trace.line?.dash === "dash";
      effectiveColor = isRef ? tokens.saturationRef : tokens.saturationLine;
      if (!isRef) t.fillcolor = tokens.saturationFill;
    }

    if (isOverlay && t.fill && t.fill !== "none") {
      t.fillcolor = colorWithAlpha(effectiveColor, 0.12);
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

function stablePaletteIndex(value: string, paletteLength: number): number {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0) % paletteLength;
}

function uniquePaletteIndex(
  key: string,
  paletteLength: number,
  used: Set<number>,
  assigned: Map<string, number>,
): number {
  const existing = assigned.get(key);
  if (existing !== undefined) return existing;

  let index = stablePaletteIndex(key, paletteLength);
  for (let attempt = 0; attempt < paletteLength && used.has(index); attempt += 1) {
    index = (index + 1) % paletteLength;
  }
  assigned.set(key, index);
  used.add(index);
  return index;
}

function colorWithAlpha(color: string, alpha: number): string {
  const match = /^#([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i.exec(color);
  if (!match) return color;
  const [, red, green, blue] = match;
  return `rgba(${parseInt(red, 16)}, ${parseInt(green, 16)}, ${parseInt(
    blue,
    16,
  )}, ${alpha})`;
}

function ChartPanelImpl({
  chart,
  theme,
  markers,
  pickingMode,
  timestampsIso,
  hours,
  viewRevision,
  uiRevision,
  plotSettings,
  traceSettingsByChartId,
  onPick,
}: Props) {
  const picking = pickingMode !== null && pickingMode !== undefined;
  const plotComponentRef = useRef<any>(null);
  const plotDivRef = useRef<any>(null);
  const plotGenerationRef = useRef(0);
  const plotQueueReconcileRequestRef = useRef(0);
  const purgingRef = useRef(false);
  const liveRequestRef = useRef(0);
  const liveFrameRef = useRef<number | null>(null);
  const liveQueueRef = useRef<Promise<void>>(Promise.resolve());
  const scheduleLiveSettingsRef = useRef<() => void>(() => undefined);
  const lastGridStateRef = useRef<{
    generation: number;
    showGrid: boolean;
  } | null>(null);
  const [plotError, setPlotError] = useState<{
    revision: string;
    message: string;
  } | null>(null);
  const figureRevision = `${viewRevision ?? chart.id}:${theme}:${
    markers?.ini ?? ""
  }:${markers?.fin ?? ""}:${picking ? "pick" : "pan"}`;
  const pendingFigureRevisionRef = useRef<string | null>(figureRevision);
  const layout = useMemo(
    () =>
      buildThemedLayout(
        chart,
        theme,
        markers,
        timestampsIso,
        hours,
        picking,
        uiRevision,
        String(viewRevision ?? chart.id),
        figureRevision,
      ),
    [
      chart,
      theme,
      markers,
      timestampsIso,
      hours,
      picking,
      uiRevision,
      figureRevision,
    ],
  );
  const traces = useMemo(() => buildThemedTraces(chart, theme), [chart, theme]);
  const [renderedFigure, setRenderedFigure] = useState(() => ({
    revision: figureRevision,
    layout,
    traces,
  }));
  const renderedFigureRef = useRef(renderedFigure);
  const desiredFigureRef = useRef({
    revision: figureRevision,
    layout,
    traces,
  });
  const figureCommitRequestRef = useRef(0);
  const figureUpdateInFlightRef = useRef(true);
  const lastSuccessfullyAppliedRevisionRef = useRef<string | null>(null);
  const mountedRef = useRef(true);
  const latestFigureRevisionRef = useRef(renderedFigure.revision);
  const liveInputsRef = useRef({
    figureRevision: renderedFigure.revision,
    layout: renderedFigure.layout,
    plotSettings,
    traceSettingsByChartId,
    traces: renderedFigure.traces,
  });
  const requestFigureCommit = useCallback(() => {
    const request = figureCommitRequestRef.current + 1;
    figureCommitRequestRef.current = request;

    const commitLatestFigure = () => {
      if (
        !mountedRef.current ||
        purgingRef.current ||
        figureCommitRequestRef.current !== request ||
        figureUpdateInFlightRef.current
      ) {
        return;
      }

      const desiredFigure = desiredFigureRef.current;
      if (desiredFigure.revision === renderedFigureRef.current.revision) {
        if (
          lastSuccessfullyAppliedRevisionRef.current !== desiredFigure.revision
        ) {
          return;
        }
        // A rapid A -> B -> A change needs no Plotly.react, but it still has
        // to release the pending gate and flush the latest live settings.
        pendingFigureRevisionRef.current = null;
        scheduleLiveSettingsRef.current();
        return;
      }

      figureUpdateInFlightRef.current = true;
      // Update the ref eagerly so another completion event cannot enqueue a
      // second Plotly.react before React commits this state.
      renderedFigureRef.current = desiredFigure;
      setRenderedFigure(desiredFigure);
    };

    void liveQueueRef.current.then(commitLatestFigure, commitLatestFigure);
  }, []);

  useLayoutEffect(() => {
    renderedFigureRef.current = renderedFigure;
    latestFigureRevisionRef.current = renderedFigure.revision;
    liveInputsRef.current = {
      figureRevision: renderedFigure.revision,
      layout: renderedFigure.layout,
      plotSettings,
      traceSettingsByChartId,
      traces: renderedFigure.traces,
    };
    // Invalidate an update that captured settings from the previous commit.
    liveRequestRef.current += 1;
  }, [plotSettings, renderedFigure, traceSettingsByChartId]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      figureCommitRequestRef.current += 1;
    };
  }, []);

  useLayoutEffect(() => {
    if (desiredFigureRef.current.revision === figureRevision) return;

    desiredFigureRef.current = {
      revision: figureRevision,
      layout,
      traces,
    };
    pendingFigureRevisionRef.current = figureRevision;
    liveRequestRef.current += 1;
    if (liveFrameRef.current !== null) {
      window.cancelAnimationFrame(liveFrameRef.current);
      liveFrameRef.current = null;
    }
    // The commit waits for liveQueue and for the currently rendered
    // Plotly.react to settle. Intermediate desired revisions are coalesced.
    requestFigureCommit();
  }, [figureRevision, layout, requestFigureCommit, traces]);

  const currentPlotError =
    plotError !== null && plotError.revision === renderedFigure.revision
      ? plotError.message
      : "";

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

  const handlePlotError = useCallback(
    (error: unknown) => {
      if (!mountedRef.current || purgingRef.current) return;
      console.error("Plotly failed to update the chart", error);
      plotQueueReconcileRequestRef.current += 1;
      figureUpdateInFlightRef.current = false;
      setPlotError({
        revision: latestFigureRevisionRef.current,
        message: "Не удалось обновить график. Измените выбор и попробуйте ещё раз.",
      });
      // If a newer declarative figure was requested while Plotly.react failed,
      // release the commit gate so that latest figure can still be applied.
      if (
        desiredFigureRef.current.revision !==
        renderedFigureRef.current.revision
      ) {
        requestFigureCommit();
      }
    },
    [requestFigureCommit],
  );
  const clearPlotError = useCallback(
    () => setPlotError((current) => (current === null ? current : null)),
    [],
  );

  const scheduleLiveSettings = useCallback(() => {
    if (purgingRef.current || !plotDivRef.current) return;
    liveRequestRef.current += 1;
    if (liveFrameRef.current !== null) return;

    liveFrameRef.current = window.requestAnimationFrame(() => {
      liveFrameRef.current = null;
      const graphDiv = plotDivRef.current;
      if (!graphDiv) return;

      const generation = plotGenerationRef.current;
      const request = liveRequestRef.current;
      const runUpdate = async () => {
        const isCurrent = () =>
          plotDivRef.current === graphDiv &&
          plotGenerationRef.current === generation &&
          liveRequestRef.current === request &&
          Boolean(graphDiv._fullLayout);

        if (!isCurrent()) return;
        const current = liveInputsRef.current;
        if (!current.plotSettings) return;

        // React-Plotly may still be applying a new data/layout revision. Wait
        // for the matching completed-figure callback instead of racing it.
        if (
          graphDiv.layout?.meta?.thermovizFigureRevision !==
          current.figureRevision
        ) {
          pendingFigureRevisionRef.current = current.figureRevision;
          return;
        }

        try {
          const styledTraces = applyLiveTraceSettings(
            current.traces,
            current.plotSettings,
            current.traceSettingsByChartId,
            chart.id,
          );
          const lineIndexes = current.traces.flatMap((trace, index) => {
            const mode = typeof trace.mode === "string" ? trace.mode : "";
            return mode.split("+").includes("lines") || (!mode && trace.line)
              ? [index]
              : [];
          });

          // One batched restyle keeps Plotly's internal GL/auto-margin state
          // consistent and leaves marker-only semantic traces untouched.
          if (lineIndexes.length > 0) {
            await Plotly.restyle(
              graphDiv,
              {
                "line.width": lineIndexes.map(
                  (index) => styledTraces[index]?.line?.width,
                ),
                opacity: lineIndexes.map(
                  (index) => styledTraces[index]?.opacity,
                ),
                mode: lineIndexes.map(
                  (index) => styledTraces[index]?.mode,
                ),
                "marker.size": lineIndexes.map(
                  (index) => styledTraces[index]?.marker?.size,
                ),
                "marker.symbol": lineIndexes.map(
                  (index) => styledTraces[index]?.marker?.symbol,
                ),
              } as any,
              lineIndexes,
            );
          }
          if (!isCurrent()) return;

          const gridState = lastGridStateRef.current;
          const shouldUpdateGrid =
            gridState?.generation !== generation ||
            gridState.showGrid !== current.plotSettings.show_grid;
          if (shouldUpdateGrid) {
            const axisKeys = Object.keys(current.layout).filter((key) =>
              /^(xaxis|yaxis)\d*$/.test(key),
            );
            const gridUpdate = Object.fromEntries(
              axisKeys.map((key) => {
                const axis = current.layout[key];
                const isOverlaidSecondaryAxis =
                  key !== "xaxis" && Boolean(axis?.overlaying);
                return [
                  `${key}.showgrid`,
                  isOverlaidSecondaryAxis
                    ? false
                    : current.plotSettings!.show_grid,
                ];
              }),
            );
            if (axisKeys.length > 0) {
              await Plotly.relayout(graphDiv, gridUpdate);
            }
            if (!isCurrent()) return;
            lastGridStateRef.current = {
              generation,
              showGrid: current.plotSettings.show_grid,
            };
          }

          clearPlotError();
        } catch (error) {
          if (isCurrent()) handlePlotError(error);
        }
      };

      // Plotly's imperative methods are not safe to overlap. Queue the latest
      // request behind the previous one; stale requests stop via isCurrent().
      liveQueueRef.current = liveQueueRef.current.then(runUpdate, runUpdate);
    });
  }, [chart.id, clearPlotError, handlePlotError]);

  useLayoutEffect(() => {
    scheduleLiveSettingsRef.current = scheduleLiveSettings;
  }, [scheduleLiveSettings]);

  const visualSettingsRevision = plotSettings
    ? `${plotSettings.line_width}:${plotSettings.line_alpha}:${
        plotSettings.show_markers ? 1 : 0
      }:${plotSettings.marker_size}:${plotSettings.marker_style}:${
        plotSettings.show_grid ? 1 : 0
      }:${Object.entries(traceSettingsByChartId ?? {})
        .sort(([left], [right]) => left.localeCompare(right))
        .map(([chartId, override]) => `${chartId}:${JSON.stringify(override)}`)
        .join("|")}`
    : "none";

  useEffect(() => {
    if (pendingFigureRevisionRef.current !== null) return;
    scheduleLiveSettings();
  }, [scheduleLiveSettings, visualSettingsRevision]);

  const reconcileAppliedFigure = useCallback(
    (graphDiv: any) => {
      const appliedRevision =
        graphDiv?.layout?.meta?.thermovizFigureRevision;
      const renderedRevision = renderedFigureRef.current.revision;
      if (appliedRevision !== renderedRevision) {
        return false;
      }

      lastSuccessfullyAppliedRevisionRef.current = appliedRevision;
      figureUpdateInFlightRef.current = false;
      const desiredRevision = desiredFigureRef.current.revision;
      if (desiredRevision !== appliedRevision) {
        pendingFigureRevisionRef.current = desiredRevision;
        requestFigureCommit();
        return true;
      }

      clearPlotError();
      if (pendingFigureRevisionRef.current === appliedRevision) {
        pendingFigureRevisionRef.current = null;
        lastGridStateRef.current = null;
        scheduleLiveSettings();
      }
      return true;
    },
    [clearPlotError, requestFigureCommit, scheduleLiveSettings],
  );

  const reconcileAfterPlotlyQueue = useCallback(
    (graphDiv: any, generation: number) => {
      const request = plotQueueReconcileRequestRef.current + 1;
      plotQueueReconcileRequestRef.current = request;
      const finish = () => {
        if (
          !mountedRef.current ||
          plotQueueReconcileRequestRef.current !== request ||
          plotGenerationRef.current !== generation ||
          plotDivRef.current !== graphDiv
        ) {
          return;
        }
        reconcileAppliedFigure(graphDiv);
      };

      // react-plotly uses onUpdate both for its completed Plotly.react and for
      // intermediate/user relayout events. Its internal promise is the only
      // reliable boundary after which an imperative restyle is safe.
      const plotlyQueue = plotComponentRef.current?.p;
      if (plotlyQueue && typeof plotlyQueue.then === "function") {
        void Promise.resolve(plotlyQueue).then(finish, (error) => {
          if (
            mountedRef.current &&
            plotQueueReconcileRequestRef.current === request
          ) {
            handlePlotError(error);
          }
        });
        return;
      }
      handlePlotError(
        new Error("The pinned react-plotly update queue is unavailable."),
      );
    },
    [handlePlotError, reconcileAppliedFigure],
  );

  const handleInitialized = useCallback(
    (_figure: unknown, graphDiv: any) => {
      purgingRef.current = false;
      plotDivRef.current = graphDiv;
      plotGenerationRef.current += 1;
      lastGridStateRef.current = null;
      reconcileAfterPlotlyQueue(graphDiv, plotGenerationRef.current);
    },
    [reconcileAfterPlotlyQueue],
  );

  const handleUpdated = useCallback(
    (_figure: unknown, graphDiv: any) => {
      if (plotDivRef.current && plotDivRef.current !== graphDiv) return;
      plotDivRef.current = graphDiv;
      reconcileAfterPlotlyQueue(graphDiv, plotGenerationRef.current);
    },
    [reconcileAfterPlotlyQueue],
  );

  const handlePurge = useCallback(() => {
    purgingRef.current = true;
    plotGenerationRef.current += 1;
    plotQueueReconcileRequestRef.current += 1;
    liveRequestRef.current += 1;
    figureCommitRequestRef.current += 1;
    figureUpdateInFlightRef.current = true;
    if (liveFrameRef.current !== null) {
      window.cancelAnimationFrame(liveFrameRef.current);
      liveFrameRef.current = null;
    }
    plotDivRef.current = null;
    pendingFigureRevisionRef.current = liveInputsRef.current.figureRevision;
    lastSuccessfullyAppliedRevisionRef.current = null;
    lastGridStateRef.current = null;
  }, []);

  const getPurgeBarrier = useCallback(() => liveQueueRef.current, []);

  return (
    <div className={`chart-panel${picking ? " chart-panel--picking" : ""}`}>
      <div className="chart-panel__inner">
        {/* Keep one Plotly/GL instance alive. datarevision updates its data;
            remounting here would leak contexts during rapid slider changes. */}
        <Plot
          ref={plotComponentRef}
          purgeBarrier={getPurgeBarrier}
          data={renderedFigure.traces}
          layout={renderedFigure.layout}
          config={plotConfig}
          style={{ width: "100%", height: "100%" }}
          useResizeHandler
          onClick={handleClick}
          onError={handlePlotError}
          onInitialized={handleInitialized}
          onUpdate={handleUpdated}
          onPurge={handlePurge}
        />
        {currentPlotError && (
          <div className="chart-panel__error" role="alert">
            <div className="empty-state__title">Ошибка отображения</div>
            <div className="empty-state__text">{currentPlotError}</div>
          </div>
        )}
      </div>
    </div>
  );
}

export const ChartPanel = memo(ChartPanelImpl);

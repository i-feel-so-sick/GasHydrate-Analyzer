import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  analyzeFile,
  analyzeInstallation,
  computeTransition,
  fetchDefaults,
  fetchReference,
  inspectFile,
} from "./lib/api";
import type {
  AnalysisResponse,
  ChartSpec,
  ChartVisualSettings,
  ChartVisualSettingsOverrides,
  DataColumn,
  DefaultsResponse,
  ExperimentConfig,
  InspectionResponse,
  InstallationAnalysisResponse,
  InstallationInfo,
  Markers,
  PickingMode,
  PlotSettingsPayload,
  ReferenceResponse,
  SetupPayload,
  TransitionResult,
} from "./lib/types";
import { ExperimentDropdown } from "./components/ExperimentDropdown";
import { LazyChartPanel as ChartPanel } from "./components/LazyChartPanel";
import { OverlayChartSettingsPanel } from "./components/OverlayChartSettingsPanel";
import { PickingStrip } from "./components/PickingStrip";
import { TransitionPanel } from "./components/TransitionPanel";
import { buildOverlayChart } from "./chartOverlay";
import {
  formatPreviewNumber,
  looksLikePressureColumn,
  MAX_LEGACY_DATA_COLUMNS,
  normalizePressureUnit,
  PRESSURE_SOURCE_UNITS,
  validateLegacySettings,
} from "./lib/legacySettings";
import { applyLiveDataSettings } from "./lib/livePlotSettings";
import { markerStyleOptions } from "./lib/plotSettingsOptions";
import { useTheme } from "./lib/theme";

type TabId = "hydrate" | "data" | "solubility";
type MenuId = "file" | "schema" | "setup" | "plot" | "experiment";
type ChartViewMode = "single" | "overlay";
type PlotSettingsScope = "all" | "individual";

const EMPTY_EXPERIMENT: ExperimentConfig = {
  installation: null,
  gas: null,
  gas_fraction_a: null,
  promoter: null,
  electrolyte: null,
  electrolyte_mass_fraction: null,
  method: null,
  reactor_volume_m3: null,
  stoichiometric_number: null,
  m_s_g: null,
  m_g_g: null,
};

const EMPTY_MARKERS: Markers = { ini: null, fin: null };

const PREVIEW_STATE_KEY = "thermoviz:preview";
const FILE_INPUT_ID = "thermoviz-source-file";
const SUPPORTED_FILE_EXTENSIONS = [".xlsx", ".xls", ".xlsm", ".csv", ".txt"];
const SUPPORTED_FILE_ACCEPT = SUPPORTED_FILE_EXTENSIONS.join(",");
const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

const pressureDisplayOptions = [
  { value: "setup", label: "Как в установке" },
  { value: "0.1 бар", label: "0.1 бар" },
  { value: "кПа", label: "кПа" },
  { value: "МПа", label: "МПа" },
  { value: "бар", label: "бар" },
  { value: "атм", label: "атм" },
  { value: "Па", label: "Па" },
  { value: "psi", label: "psi" },
  { value: "мм рт. ст.", label: "мм рт. ст." },
];

// ─── Icons ────────────────────────────────────────────────────────────
const iconProps = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

const IconAlert = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <circle cx="12" cy="12" r="10" />
    <line x1="12" y1="8" x2="12" y2="12" />
    <line x1="12" y1="16" x2="12.01" y2="16" />
  </svg>
);

const IconClose = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <line x1="6" y1="6" x2="18" y2="18" />
    <line x1="18" y1="6" x2="6" y2="18" />
  </svg>
);

const IconTrash = ({ size = 13 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <polyline points="3 6 5 6 21 6" />
    <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
    <path d="M10 11v6M14 11v6" />
    <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
  </svg>
);

const IconPlus = ({ size = 13 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <line x1="12" y1="5" x2="12" y2="19" />
    <line x1="5" y1="12" x2="19" y2="12" />
  </svg>
);

const IconSun = ({ size = 15 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
  </svg>
);

const IconMoon = ({ size = 15 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
  </svg>
);

const IconDownload = ({ size = 13 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
    <polyline points="7 10 12 15 17 10" />
    <line x1="12" y1="15" x2="12" y2="3" />
  </svg>
);

const IconFile = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <polyline points="14 2 14 8 20 8" />
  </svg>
);

const IconSchema = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <rect x="3" y="3" width="7" height="7" rx="1" />
    <rect x="14" y="3" width="7" height="7" rx="1" />
    <rect x="3" y="14" width="7" height="7" rx="1" />
    <rect x="14" y="14" width="7" height="7" rx="1" />
  </svg>
);

const IconBeaker = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <path d="M9 3h6M10 3v6.5L4.5 19a2 2 0 0 0 1.7 3h11.6a2 2 0 0 0 1.7-3L14 9.5V3" />
    <path d="M7 14h10" />
  </svg>
);

const IconChart = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <line x1="3" y1="20" x2="21" y2="20" />
    <polyline points="4 15 9 10 13 14 20 7" />
  </svg>
);

const IconFlask = ({ size = 14 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <path d="M14 2v6l5 11a2 2 0 0 1-1.8 3H6.8A2 2 0 0 1 5 19l5-11V2" />
    <path d="M10 2h4" />
    <circle cx="12" cy="16" r="1" />
  </svg>
);

const IconChevronDown = ({ size = 12 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <polyline points="6 9 12 15 18 9" />
  </svg>
);

const IconChevronUp = ({ size = 12 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" {...iconProps}>
    <polyline points="18 15 12 9 6 15" />
  </svg>
);

// ─── Helpers ──────────────────────────────────────────────────────────

function toCSV(rows: Record<string, string | number | null>[]): string {
  if (rows.length === 0) return "";
  const keys = Object.keys(rows[0]);
  const escape = (v: unknown) => {
    const raw = v === null || v === undefined ? "" : String(v);
    // Spreadsheet programs may execute cells beginning with these characters
    // as formulas. Preserve numeric values, but neutralize untrusted strings
    // (including uploaded column headers) before CSV quoting.
    const s =
      typeof v === "string" && /^[\t\r ]*[=+\-@]/.test(raw) ? `'${raw}` : raw;
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [keys.map(escape).join(",")];
  for (const row of rows) {
    lines.push(keys.map((k) => escape(row[k])).join(","));
  }
  return lines.join("\n");
}

function downloadFile(content: string, filename: string, mime = "text/csv;charset=utf-8;") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function readStoredBool(key: string, fallback: boolean): boolean {
  if (typeof window === "undefined") return fallback;
  const v = localStorage.getItem(key);
  if (v === "1") return true;
  if (v === "0") return false;
  return fallback;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function isAbortError(error: unknown): boolean {
  return (
    !!error &&
    typeof error === "object" &&
    "name" in error &&
    (error as { name?: unknown }).name === "AbortError"
  );
}

function isSupportedFile(file: File): boolean {
  const lowerName = file.name.toLocaleLowerCase();
  return SUPPORTED_FILE_EXTENSIONS.some((extension) =>
    lowerName.endsWith(extension),
  );
}

function isPositiveFinite(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

function isUnitFraction(value: number | null | undefined): value is number {
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    value >= 0 &&
    value <= 1
  );
}

function validateHydrateMapping(
  inspection: InspectionResponse,
  installation: InstallationInfo,
  timeColumn: string | null,
  columnOverrides: Record<string, string>,
  unitOverrides: Record<string, string>,
): string {
  const availableColumns = new Set(inspection.columns);
  const resolvedTimeColumn = timeColumn?.trim() ?? "";
  if (!resolvedTimeColumn) return "Выберите столбец времени.";
  if (!availableColumns.has(resolvedTimeColumn)) {
    return `Столбец времени «${resolvedTimeColumn}» отсутствует в файле.`;
  }

  const roles = new Set(installation.channels.map((channel) => channel.role));
  const unsupportedRoles = [
    ...Object.keys(columnOverrides),
    ...Object.keys(unitOverrides),
  ].filter((role) => !roles.has(role));
  if (unsupportedRoles.length > 0) {
    return "Сбросьте устаревшие переопределения каналов выбранной установки.";
  }

  const assignedColumns = new Map<string, string>();
  const missingRequired: string[] = [];
  for (const channel of installation.channels) {
    const column = (columnOverrides[channel.role] || channel.default_column).trim();
    if (!column) return `Не задана колонка канала «${channel.label}».`;
    if (column === resolvedTimeColumn) {
      return `Колонка «${column}» не может быть одновременно временем и каналом «${channel.label}».`;
    }
    const previousRole = assignedColumns.get(column);
    if (previousRole) {
      return `Колонка «${column}» назначена сразу каналам «${previousRole}» и «${channel.label}».`;
    }
    assignedColumns.set(column, channel.label);
    if (channel.required && !availableColumns.has(column)) {
      missingRequired.push(column);
    }
  }
  if (missingRequired.length > 0) {
    return `В файле отсутствуют обязательные колонки: ${missingRequired.join(", ")}.`;
  }
  return "";
}

function recordsEqual(
  left: Record<string, string>,
  right: Record<string, string>,
): boolean {
  const leftKeys = Object.keys(left);
  const rightKeys = Object.keys(right);
  return (
    leftKeys.length === rightKeys.length &&
    leftKeys.every((key) => left[key] === right[key])
  );
}

function mergeInspectionIntoSetup(
  setup: SetupPayload,
  inspection: InspectionResponse | null,
): SetupPayload {
  if (!inspection) return setup;
  return {
    ...setup,
    time_column: inspection.suggested_time_column ?? "",
    // A successful inspection belongs to a new file.  Keeping a previous
    // file's mapping when no numeric columns were suggested makes the next
    // analysis fail against columns that are not present in this file.
    data_columns: inspection.suggested_data_columns,
  };
}

type OverlaySelectionState = {
  ids: string[];
  warning: string;
};

type OverlaySelectionAction =
  | { type: "clear-warning" }
  | { type: "filter"; chartIds: string[] }
  | { type: "reset" }
  | { type: "seed"; chartId: string | null }
  | { type: "toggle"; chartId: string; charts: ChartSpec[] };

const EMPTY_OVERLAY_SELECTION: OverlaySelectionState = {
  ids: [],
  warning: "",
};

type DismissibleWarning = {
  id: string;
  message: string;
};

function WarningAlert({
  message,
  onDismiss,
}: {
  message: string;
  onDismiss: () => void;
}) {
  return (
    <div className="alert alert--warning alert--dismissible" role="status">
      <button
        type="button"
        className="alert__dismiss"
        onClick={onDismiss}
        aria-label="Закрыть предупреждение"
        title="Закрыть"
      >
        <IconClose size={13} />
      </button>
      <IconAlert size={14} />
      <span>{message}</span>
    </div>
  );
}

function overlaySelectionReducer(
  state: OverlaySelectionState,
  action: OverlaySelectionAction,
): OverlaySelectionState {
  switch (action.type) {
    case "clear-warning":
      return state.warning ? { ...state, warning: "" } : state;

    case "filter": {
      const availableIds = new Set(action.chartIds);
      const ids = state.ids.filter((id) => availableIds.has(id));
      if (ids.length === state.ids.length && state.warning === "") return state;
      return { ids, warning: "" };
    }

    case "reset":
      return state.ids.length === 0 && state.warning === ""
        ? state
        : EMPTY_OVERLAY_SELECTION;

    case "seed":
      if (state.ids.length > 0) {
        return state.warning ? { ...state, warning: "" } : state;
      }
      return action.chartId ? { ids: [action.chartId], warning: "" } : state;

    case "toggle": {
      if (state.ids.includes(action.chartId)) {
        return {
          ids: state.ids.filter((id) => id !== action.chartId),
          warning: "",
        };
      }

      const ids = [...state.ids, action.chartId];
      const selectedIds = new Set(ids);
      const selectedCharts = action.charts.filter((chart) =>
        selectedIds.has(chart.id),
      );
      const overlay = buildOverlayChart(selectedCharts);
      if (overlay.warning) {
        return { ...state, warning: overlay.warning };
      }
      return { ids, warning: "" };
    }
  }
  return state;
}

// ─── App ─────────────────────────────────────────────────────────────

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();

  const [, setDefaults] = useState<DefaultsResponse | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [inspection, setInspection] = useState<InspectionResponse | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [setup, setSetup] = useState<SetupPayload | null>(null);
  const [plotSettings, setPlotSettings] = useState<PlotSettingsPayload | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("hydrate");
  const [activeChartId, setActiveChartId] = useState<string>("");
  const [chartViewMode, setChartViewMode] = useState<ChartViewMode>("single");
  const [plotSettingsScope, setPlotSettingsScope] =
    useState<PlotSettingsScope>("all");
  const [overlayChartSettings, setOverlayChartSettings] =
    useState<ChartVisualSettingsOverrides>({});
  const [overlaySelection, dispatchOverlaySelection] = useReducer(
    overlaySelectionReducer,
    EMPTY_OVERLAY_SELECTION,
  );
  const [chartDataGeneration, bumpChartDataGeneration] = useReducer(
    (value: number) => value + 1,
    0,
  );
  const [isInspecting, setIsInspecting] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [error, setError] = useState<string>("");
  const [hydrateReferenceError, setHydrateReferenceError] =
    useState<string>("");
  const [dismissedWarningIds, setDismissedWarningIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [openMenu, setOpenMenu] = useState<MenuId | null>(null);
  const [isDragover, setIsDragover] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(() =>
    readStoredBool(PREVIEW_STATE_KEY, false),
  );

  // ─── Hydrate-formation flow (ТЗ §1–§7) ──────────────────────
  const [reference, setReference] = useState<ReferenceResponse | null>(null);
  const [experiment, setExperiment] =
    useState<ExperimentConfig>(EMPTY_EXPERIMENT);
  const [installationAnalysis, setInstallationAnalysis] =
    useState<InstallationAnalysisResponse | null>(null);
  const [hydrateTimeColumn, setHydrateTimeColumn] = useState<string | null>(null);
  const [hydrateColumnOverrides, setHydrateColumnOverrides] = useState<
    Record<string, string>
  >({});
  const [hydrateUnitOverrides, setHydrateUnitOverrides] = useState<
    Record<string, string>
  >({});
  const [markers, setMarkers] = useState<Markers>(EMPTY_MARKERS);
  const [pickingMode, setPickingMode] = useState<PickingMode>(null);
  const [transitionResult, setTransitionResult] =
    useState<TransitionResult | null>(null);
  const [transitionError, setTransitionError] = useState<string>("");
  const [isComputingTransition, setIsComputingTransition] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const menubarRef = useRef<HTMLDivElement>(null);
  const inspectGenerationRef = useRef(0);
  const analyzeGenerationRef = useRef(0);
  const latestInspectionRef = useRef<InspectionResponse | null>(null);
  const inspectAbortRef = useRef<AbortController | null>(null);
  const analyzeAbortRef = useRef<AbortController | null>(null);
  const activeTabRef = useRef<TabId>(activeTab);
  const overlaySelectedIds = overlaySelection.ids;
  const overlayWarning = overlaySelection.warning;

  const liveDataCharts = useMemo(() => {
    if (!analysis) return [];
    if (!plotSettings) return analysis.data_charts;
    return applyLiveDataSettings(
      analysis.data_charts,
      analysis.units,
      analysis.setup,
      plotSettings,
    );
  }, [
    analysis,
    plotSettings?.pressure_display_unit,
    plotSettings?.signal_downsample_factor,
  ]);
  const liveSolubilityCharts = useMemo(() => {
    if (!analysis) return [];
    if (!plotSettings) return analysis.solubility_charts;
    return applyLiveDataSettings(
      analysis.solubility_charts,
      {},
      analysis.setup,
      plotSettings,
    );
  }, [
    analysis,
    plotSettings?.pressure_display_unit,
    plotSettings?.signal_downsample_factor,
  ]);
  const activeCharts = useMemo(() => {
    if (activeTab === "hydrate") return installationAnalysis?.charts ?? [];
    if (activeTab === "data") return liveDataCharts;
    return liveSolubilityCharts;
  }, [
    activeTab,
    installationAnalysis,
    liveDataCharts,
    liveSolubilityCharts,
  ]);
  const activeChart =
    activeCharts.find((c) => c.id === activeChartId) ?? activeCharts[0] ?? null;
  const overlaySelectedCharts = useMemo(
    () => activeCharts.filter((chart) => overlaySelectedIds.includes(chart.id)),
    [activeCharts, overlaySelectedIds],
  );
  const overlayResult = useMemo(
    () => buildOverlayChart(overlaySelectedCharts),
    [overlaySelectedCharts],
  );
  const isOverlayMode = chartViewMode === "overlay";
  const singleOverlayChart =
    overlaySelectedCharts.length === 1 ? overlaySelectedCharts[0] : null;
  const displayedChart = isOverlayMode
    ? overlayResult.chart ?? singleOverlayChart
    : activeChart;
  const currentOverlayWarning = isOverlayMode
    ? overlayWarning || overlayResult.warning
    : "";
  const hasActiveAnalysis =
    activeTab === "hydrate" ? installationAnalysis !== null : analysis !== null;
  const activeWarnings =
    activeTab === "hydrate"
      ? installationAnalysis?.warnings ?? []
      : analysis?.warnings ?? [];
  const warningScope = `${
    activeTab === "hydrate" ? "hydrate" : "legacy"
  }:${chartDataGeneration}`;
  const dismissibleWarnings = useMemo<DismissibleWarning[]>(() => {
    const warnings = activeWarnings.map((message, index) => ({
      id: `${warningScope}:analysis:${index}:${message}`,
      message,
    }));
    if (currentOverlayWarning) {
      warnings.push({
        id: `${warningScope}:overlay:${overlaySelectedIds.join("|")}:${currentOverlayWarning}`,
        message: currentOverlayWarning,
      });
    }
    return warnings.filter((warning) => !dismissedWarningIds.has(warning.id));
  }, [
    activeWarnings,
    currentOverlayWarning,
    dismissedWarningIds,
    overlaySelectedIds,
    warningScope,
  ]);
  const visibleError =
    error || (activeTab === "hydrate" ? hydrateReferenceError : "");
  const selectedInstallation = reference?.installations.find(
    (installation) => installation.key === experiment.installation,
  );
  const hydrateMappingError = useMemo(() => {
    if (!inspection || !experiment.installation) return "";
    if (!selectedInstallation) return "Профиль выбранной установки не найден.";
    return validateHydrateMapping(
      inspection,
      selectedInstallation,
      hydrateTimeColumn,
      hydrateColumnOverrides,
      hydrateUnitOverrides,
    );
  }, [
    experiment.installation,
    hydrateColumnOverrides,
    hydrateTimeColumn,
    hydrateUnitOverrides,
    inspection,
    selectedInstallation,
  ]);
  const legacySettingsError = useMemo(
    () =>
      setup && plotSettings
        ? validateLegacySettings(setup, plotSettings)
        : "",
    [plotSettings, setup],
  );
  const analysisConfigurationError =
    activeTab === "hydrate" ? hydrateMappingError : legacySettingsError;
  const chartSelectionSignature = isOverlayMode
    ? overlaySelectedIds.join("|") || "none"
    : "single";
  const chartIdentityRevision = displayedChart
    ? `${activeTab}:${chartDataGeneration}:${chartViewMode}:${chartSelectionSignature}:${displayedChart.id}:${
        activeTab === "hydrate" ? "hydrate" : "legacy"
      }`
    : `${activeTab}:${chartDataGeneration}:${chartViewMode}:${chartSelectionSignature}:empty`;
  const chartViewRevision =
    activeTab !== "hydrate"
      ? `${chartIdentityRevision}:${plotSettings?.pressure_display_unit ?? ""}:${
          plotSettings?.signal_downsample_factor ?? 1
        }`
      : chartIdentityRevision;
  const chartUiRevision =
    activeTab !== "hydrate"
      ? `${chartIdentityRevision}:${plotSettings?.pressure_display_unit ?? ""}`
      : chartIdentityRevision;

  useEffect(() => {
    fetchDefaults()
      .then((payload) => {
        setDefaults(payload);
        setSetup((current) =>
          current ?? mergeInspectionIntoSetup(payload.setup, latestInspectionRef.current),
        );
        setPlotSettings((current) => current ?? payload.plot_settings);
      })
      .catch((e) => setError(errorMessage(e)));
    fetchReference()
      .then((payload) => {
        setReference(payload);
        setHydrateReferenceError("");
      })
      .catch((e) => setHydrateReferenceError(errorMessage(e)));
  }, []);

  useEffect(() => {
    if (!activeCharts.length) return;
    if (!activeCharts.some((c) => c.id === activeChartId)) {
      setActiveChartId(activeCharts[0].id);
    }
  }, [activeCharts, activeChartId]);

  useEffect(() => {
    dispatchOverlaySelection({
      type: "filter",
      chartIds: activeCharts.map((chart) => chart.id),
    });
  }, [activeCharts]);

  useEffect(() => {
    setDismissedWarningIds(new Set());
  }, [chartDataGeneration]);

  useEffect(() => {
    setPlotSettingsScope("all");
    setOverlayChartSettings({});
  }, [activeTab, chartDataGeneration]);

  useEffect(
    () => () => {
      inspectAbortRef.current?.abort();
      analyzeAbortRef.current?.abort();
    },
    [],
  );

  // Cancel picking when leaving the hydrate tab.
  useEffect(() => {
    if (activeTab !== "hydrate") setPickingMode(null);
  }, [activeTab]);

  useEffect(() => {
    localStorage.setItem(PREVIEW_STATE_KEY, previewOpen ? "1" : "0");
  }, [previewOpen]);

  // Close dropdown on outside click / Escape
  useEffect(() => {
    if (!openMenu) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpenMenu(null);
    }
    function onClick(e: MouseEvent) {
      const t = e.target as HTMLElement;
      if (!t.closest(".menu-wrap")) setOpenMenu(null);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [openMenu]);

  useEffect(() => {
    if (!isOverlayMode) setPlotSettingsScope("all");
  }, [isOverlayMode]);

  const resetChartView = useCallback(() => {
    setChartViewMode("single");
    dispatchOverlaySelection({ type: "reset" });
    setActiveChartId("");
    bumpChartDataGeneration();
  }, []);

  const invalidateHydrateAnalysis = useCallback(() => {
    analyzeGenerationRef.current += 1;
    analyzeAbortRef.current?.abort();
    analyzeAbortRef.current = null;
    setIsAnalyzing(false);
    setInstallationAnalysis(null);
    setMarkers(EMPTY_MARKERS);
    setPickingMode(null);
    setTransitionResult(null);
    setTransitionError("");
    setError("");
    resetChartView();
  }, [resetChartView]);

  const invalidateLegacyAnalysis = useCallback(() => {
    analyzeGenerationRef.current += 1;
    analyzeAbortRef.current?.abort();
    analyzeAbortRef.current = null;
    setIsAnalyzing(false);
    setAnalysis(null);
    setError("");
    resetChartView();
  }, [resetChartView]);

  const processFile = useCallback(async (file: File) => {
    inspectAbortRef.current?.abort();
    analyzeAbortRef.current?.abort();
    analyzeAbortRef.current = null;
    const controller = new AbortController();
    inspectAbortRef.current = controller;
    const inspectGeneration = inspectGenerationRef.current + 1;
    inspectGenerationRef.current = inspectGeneration;
    analyzeGenerationRef.current += 1;
    setSelectedFile(file);
    setInspection(null);
    latestInspectionRef.current = null;
    setAnalysis(null);
    setInstallationAnalysis(null);
    setHydrateTimeColumn(null);
    setHydrateColumnOverrides({});
    setHydrateUnitOverrides({});
    setIsAnalyzing(false);
    resetChartView();
    setMarkers(EMPTY_MARKERS);
    setPickingMode(null);
    setTransitionResult(null);
    setTransitionError("");
    setError("");
    setIsInspecting(true);
    try {
      const inspected = await inspectFile(file, controller.signal);
      if (inspectGeneration !== inspectGenerationRef.current) return;
      latestInspectionRef.current = inspected;
      setInspection(inspected);
      setHydrateTimeColumn(inspected.suggested_time_column ?? null);
      setHydrateColumnOverrides({});
      setSetup((current) =>
        current ? mergeInspectionIntoSetup(current, inspected) : current,
      );
    } catch (e) {
      if (inspectGeneration !== inspectGenerationRef.current) return;
      if (isAbortError(e)) return;
      setSelectedFile(null);
      setInspection(null);
      latestInspectionRef.current = null;
      setError(errorMessage(e));
    } finally {
      if (inspectGeneration === inspectGenerationRef.current) {
        inspectAbortRef.current = null;
        setIsInspecting(false);
      }
    }
  }, [resetChartView]);

  function rejectFile(message: string) {
    inspectGenerationRef.current += 1;
    inspectAbortRef.current?.abort();
    inspectAbortRef.current = null;
    setIsInspecting(false);
    setSelectedFile(null);
    setInspection(null);
    latestInspectionRef.current = null;
    setHydrateTimeColumn(null);
    setHydrateColumnOverrides({});
    setHydrateUnitOverrides({});
    setIsComputingTransition(false);
    invalidateHydrateAnalysis();
    invalidateLegacyAnalysis();
    setError(message);
  }

  function handleFileInput(file: File | null) {
    if (!file) return;
    if (!isSupportedFile(file)) {
      rejectFile(
        `Неподдерживаемый формат. Выберите файл ${SUPPORTED_FILE_EXTENSIONS.join(
          ", ",
        )}.`,
      );
      return;
    }
    if (file.size === 0) {
      rejectFile("Файл пустой. Выберите таблицу с данными.");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      rejectFile("Файл слишком большой. Максимальный размер — 50 МБ.");
      return;
    }
    processFile(file);
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    setIsDragover(false);
    const file = e.dataTransfer.files[0];
    if (!file) return;
    handleFileInput(file);
  }

  const handleAnalyze = useCallback(async () => {
    if (!selectedFile) {
      setError("Сначала выберите файл.");
      return;
    }
    if (isInspecting) {
      setError("Дождитесь окончания чтения файла.");
      return;
    }
    if (!inspection) {
      setError("Файл не прошёл предварительную проверку. Выберите его заново.");
      return;
    }

    if (activeTab === "hydrate") {
      if (!experiment.installation) {
        setError("Выберите установку в меню «Эксперимент».");
        return;
      }
      if (!experiment.method) {
        setError("Для выбранной установки пока нет доступной методики.");
        return;
      }
      if (hydrateMappingError) {
        setError(hydrateMappingError);
        return;
      }
    } else {
      if (!setup || !plotSettings) {
        setError("Сначала выберите файл и проверьте схему.");
        return;
      }
      if (legacySettingsError) {
        setError(legacySettingsError);
        return;
      }
    }

    const analyzeGeneration = analyzeGenerationRef.current + 1;
    analyzeGenerationRef.current = analyzeGeneration;
    analyzeAbortRef.current?.abort();
    const controller = new AbortController();
    analyzeAbortRef.current = controller;
    setIsAnalyzing(true);
    setError("");
    setOpenMenu(null);

    if (activeTab === "hydrate") {
      try {
        const result = await analyzeInstallation(
          selectedFile,
          experiment.installation!,
          hydrateTimeColumn,
          hydrateColumnOverrides,
          hydrateUnitOverrides,
          controller.signal,
        );
        if (analyzeGeneration !== analyzeGenerationRef.current) return;
        setInstallationAnalysis(result);
        setMarkers(EMPTY_MARKERS);
        setChartViewMode("single");
        dispatchOverlaySelection({ type: "reset" });
        setTransitionResult(null);
        setTransitionError("");
        setActiveChartId(result.charts[0]?.id ?? "");
        bumpChartDataGeneration();
      } catch (e) {
        if (analyzeGeneration !== analyzeGenerationRef.current) return;
        if (isAbortError(e)) return;
        setError(errorMessage(e));
      } finally {
        if (analyzeGeneration === analyzeGenerationRef.current) {
          analyzeAbortRef.current = null;
          setIsAnalyzing(false);
        }
      }
      return;
    }

    try {
      // Keep an unthinned display source in memory. Additional thinning is a
      // reversible client-side view and therefore updates without another
      // upload or physical CO₂ calculation.
      const analysisPlotSettings = {
        ...plotSettings!,
        signal_downsample_factor: 1,
      };
      const result = await analyzeFile(
        selectedFile,
        setup!,
        analysisPlotSettings,
        controller.signal,
      );
      if (analyzeGeneration !== analyzeGenerationRef.current) return;
      setAnalysis(result);
      setChartViewMode("single");
      dispatchOverlaySelection({ type: "reset" });
      const firstChart =
        activeTabRef.current === "solubility"
          ? result.solubility_charts[0]
          : result.data_charts[0];
      setActiveChartId(firstChart?.id ?? "");
      bumpChartDataGeneration();
    } catch (e) {
      if (analyzeGeneration !== analyzeGenerationRef.current) return;
      if (isAbortError(e)) return;
      setError(errorMessage(e));
    } finally {
      if (analyzeGeneration === analyzeGenerationRef.current) {
        analyzeAbortRef.current = null;
        setIsAnalyzing(false);
      }
    }
  }, [
    activeTab,
    experiment.installation,
    experiment.method,
    hydrateColumnOverrides,
    hydrateMappingError,
    hydrateUnitOverrides,
    hydrateTimeColumn,
    inspection,
    isInspecting,
    selectedFile,
    legacySettingsError,
    setup,
    plotSettings,
  ]);

  // ─── Auto-compute §7 when both markers & required config are ready ──

  // Build a human-readable list of fields still missing for the §7 calculation.
  // Only populated after an installation analysis exists (user already uploaded & plotted).
  const selectedGasInfo = reference?.gases.find(
    (gas) => gas.key === experiment.gas,
  );
  const gasFractionReady =
    !selectedGasInfo?.is_mixture || isUnitFraction(experiment.gas_fraction_a);
  const electrolyteFractionReady =
    !experiment.electrolyte ||
    experiment.electrolyte === "none" ||
    isUnitFraction(experiment.electrolyte_mass_fraction);

  const missingFields: string[] = installationAnalysis
    ? [
        !experiment.gas && "Газ",
        !gasFractionReady && "Доля компонента газа x₁ (0…1)",
        !experiment.method && "Методика",
        !electrolyteFractionReady && "Массовая доля электролита (0…1)",
        !isPositiveFinite(experiment.reactor_volume_m3) &&
          "Объём реактора (> 0 м³)",
        !isPositiveFinite(experiment.stoichiometric_number) &&
          "Стехиометрия N (> 0)",
        !isPositiveFinite(experiment.m_s_g) && "Масса раствора mₛ (> 0 г)",
        !isPositiveFinite(experiment.m_g_g) && "Масса газа mg (> 0 г)",
      ].filter(Boolean) as string[]
    : [];

  const isExperimentReady =
    experiment.installation !== null &&
    experiment.gas !== null &&
    gasFractionReady &&
    electrolyteFractionReady &&
    experiment.method !== null &&
    isPositiveFinite(experiment.reactor_volume_m3) &&
    isPositiveFinite(experiment.stoichiometric_number) &&
    isPositiveFinite(experiment.m_s_g) &&
    isPositiveFinite(experiment.m_g_g);

  const markerOrderError = (() => {
    if (!installationAnalysis || !markers.ini || !markers.fin) return "";
    const initialIndex = installationAnalysis.timestamps_iso.indexOf(markers.ini);
    const finalIndex = installationAnalysis.timestamps_iso.indexOf(markers.fin);
    return initialIndex < 0 || finalIndex <= initialIndex
      ? "Маркер конца должен быть позже маркера начала."
      : "";
  })();

  useEffect(() => {
    if (activeTab !== "hydrate") {
      setIsComputingTransition(false);
      return;
    }
    if (markerOrderError) {
      setIsComputingTransition(false);
      setTransitionResult(null);
      setTransitionError(markerOrderError);
      return;
    }
    if (
      !installationAnalysis ||
      !markers.ini ||
      !markers.fin ||
      !isExperimentReady
    ) {
      setIsComputingTransition(false);
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    setIsComputingTransition(false);
    setTransitionError("");
    const timeoutId = window.setTimeout(() => {
      if (cancelled) return;
      setIsComputingTransition(true);
      void computeTransition(
        installationAnalysis.file_token,
        experiment,
        { timestamp_iso: markers.ini! },
        { timestamp_iso: markers.fin! },
        controller.signal,
      )
        .then((res) => {
          if (cancelled) return;
          setTransitionResult(res);
        })
        .catch((e) => {
          if (cancelled) return;
          if (isAbortError(e)) return;
          setTransitionError(errorMessage(e));
          setTransitionResult(null);
        })
        .finally(() => {
          if (!cancelled) setIsComputingTransition(false);
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
      controller.abort();
    };
  }, [
    activeTab,
    installationAnalysis,
    markers,
    experiment,
    isExperimentReady,
    markerOrderError,
  ]);

  const handlePick = useCallback(
    (timestampIso: string) => {
      if (!pickingMode) return;
      setMarkers((cur) => ({ ...cur, [pickingMode]: timestampIso }));
      setPickingMode(null);
      setTransitionResult(null);
      setTransitionError("");
    },
    [pickingMode],
  );

  const handleSetMarker = useCallback((kind: "ini" | "fin", timestampIso: string) => {
    setMarkers((cur) => ({ ...cur, [kind]: timestampIso }));
    setPickingMode(null);
    setTransitionResult(null);
    setTransitionError("");
  }, []);

  const handleResetMarker = useCallback((kind: "ini" | "fin") => {
    setMarkers((cur) => ({ ...cur, [kind]: null }));
    setTransitionResult(null);
    setTransitionError("");
  }, []);

  const handleResetAllMarkers = useCallback(() => {
    setMarkers(EMPTY_MARKERS);
    setPickingMode(null);
    setTransitionResult(null);
    setTransitionError("");
  }, []);

  const handleExperimentChange = useCallback(
    (patch: Partial<ExperimentConfig>) => {
      if (
        patch.installation !== undefined &&
        patch.installation !== experiment.installation
      ) {
        setHydrateColumnOverrides({});
        setHydrateUnitOverrides({});
        invalidateHydrateAnalysis();
      }
      setExperiment((cur) => ({ ...cur, ...patch }));
      setTransitionResult(null);
      setTransitionError("");
    },
    [experiment.installation, invalidateHydrateAnalysis],
  );

  const handleHydrateTimeColumnChange = useCallback(
    (value: string | null) => {
      if (value === hydrateTimeColumn) return;
      setHydrateTimeColumn(value);
      invalidateHydrateAnalysis();
    },
    [hydrateTimeColumn, invalidateHydrateAnalysis],
  );

  const handleHydrateColumnOverridesChange = useCallback(
    (next: Record<string, string>) => {
      if (recordsEqual(next, hydrateColumnOverrides)) return;
      setHydrateColumnOverrides(next);
      invalidateHydrateAnalysis();
    },
    [hydrateColumnOverrides, invalidateHydrateAnalysis],
  );

  const handleHydrateUnitOverridesChange = useCallback(
    (next: Record<string, string>) => {
      if (recordsEqual(next, hydrateUnitOverrides)) return;
      setHydrateUnitOverrides(next);
      invalidateHydrateAnalysis();
    },
    [hydrateUnitOverrides, invalidateHydrateAnalysis],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "o") {
        e.preventDefault();
        fileInputRef.current?.click();
      } else if (
        mod &&
        e.key === "Enter" &&
        selectedFile &&
        !isAnalyzing &&
        !isInspecting
      ) {
        e.preventDefault();
        handleAnalyze();
      } else if (mod && e.key.toLowerCase() === "d") {
        e.preventDefault();
        toggleTheme();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [selectedFile, isAnalyzing, isInspecting, handleAnalyze, toggleTheme]);

  function replaceSetup(next: SetupPayload) {
    setSetup(next);
    invalidateLegacyAnalysis();
  }

  function patchSetup(patch: Partial<SetupPayload>) {
    if (!setup) return;
    replaceSetup({ ...setup, ...patch });
  }

  function patchPlotSettings(patch: Partial<PlotSettingsPayload>) {
    if (!plotSettings) return;
    setPlotSettings({ ...plotSettings, ...patch });
  }

  function patchOverlayChartSettings(
    chartId: string,
    patch: Partial<ChartVisualSettings>,
  ) {
    setOverlayChartSettings((current) => ({
      ...current,
      [chartId]: { ...current[chartId], ...patch },
    }));
  }

  function resetOverlayChartSettings(chartId: string) {
    setOverlayChartSettings((current) => {
      if (!current[chartId]) return current;
      const next = { ...current };
      delete next[chartId];
      return next;
    });
  }

  function updateColumn(index: number, patch: Partial<DataColumn>) {
    if (!setup) return;
    replaceSetup({
      ...setup,
      data_columns: setup.data_columns.map((c, i) => (i === index ? { ...c, ...patch } : c)),
    });
  }

  function addColumn() {
    if (!setup) return;
    if (setup.data_columns.length >= MAX_LEGACY_DATA_COLUMNS) return;
    replaceSetup({
      ...setup,
      data_columns: [...setup.data_columns, { column: "", unit: "", required: true }],
    });
  }

  function removeColumn(index: number) {
    if (!setup) return;
    replaceSetup({
      ...setup,
      data_columns: setup.data_columns.filter((_, i) => i !== index),
    });
  }

  function exportPreviewAsCSV() {
    if (!analysis?.preview_rows.length) return;
    const csv = toCSV(analysis.preview_rows);
    const filename = analysis.filename
      ? `${analysis.filename.replace(/\.[^.]+$/, "")}-preview.csv`
      : "thermoviz-preview.csv";
    downloadFile(csv, filename);
  }

  const uploadZoneClass = [
    "upload-zone",
    isDragover && "upload-zone--dragover",
    selectedFile && !isInspecting && "upload-zone--has-file",
    isInspecting && "upload-zone--loading",
  ]
    .filter(Boolean)
    .join(" ");

  const isMac =
    typeof navigator !== "undefined" && /mac/i.test(navigator.platform);
  const modKey = isMac ? "⌘" : "Ctrl";

  // ─── Menu definitions ───────────────────────────────────────────
  type MenuDef = {
    id: MenuId;
    label: string;
    icon: ReactNode;
    badge?: ReactNode;
    status?: "ok" | "idle";
    dropdownClass?: string;
  };

  const experimentInstallationLabel = experiment.installation
    ? reference?.installations.find((i) => i.key === experiment.installation)
        ?.label ?? experiment.installation
    : null;

  const baseMenus: MenuDef[] = [
    {
      id: "file",
      label: "Файл",
      icon: <IconFile size={14} />,
      badge: selectedFile ? (
        <span className="menu-btn__filename">{selectedFile.name}</span>
      ) : undefined,
      status: selectedFile ? "ok" : "idle",
    },
  ];

  const hydrateMenus: MenuDef[] = [
    {
      id: "experiment",
      label: "Эксперимент",
      icon: <IconFlask size={14} />,
      badge: experimentInstallationLabel ? (
        <span className="menu-btn__meta">{experimentInstallationLabel}</span>
      ) : undefined,
      status: isExperimentReady ? "ok" : "idle",
      dropdownClass: "menu-dropdown--wide",
    },
  ];

  const legacyMenus: MenuDef[] = [
    {
      id: "schema",
      label: "Схема",
      icon: <IconSchema size={14} />,
      badge: setup ? (
        <span className="menu-btn__count">{setup.data_columns.length}</span>
      ) : undefined,
    },
    {
      id: "setup",
      label: "Установка",
      icon: <IconBeaker size={14} />,
      badge: setup ? (
        <span className="menu-btn__meta">
          {setup.vessel_volume_ml}/{setup.water_volume_ml}
        </span>
      ) : undefined,
    },
    {
      id: "plot",
      label: "Графики",
      icon: <IconChart size={14} />,
      badge: plotSettings ? (
        <span className="menu-btn__meta">
          {pressureDisplayOptions.find(
            (o) => o.value === plotSettings.pressure_display_unit,
          )?.label?.replace("Как в установке", "по установке") ?? "—"}
        </span>
      ) : undefined,
      dropdownClass: "menu-dropdown--wide",
    },
  ];

  const menus: MenuDef[] =
    activeTab === "hydrate"
      ? [...baseMenus, ...hydrateMenus]
      : [...baseMenus, ...legacyMenus];

  function toggleMenu(id: MenuId) {
    setOpenMenu((cur) => (cur === id ? null : id));
  }

  function handleSelectTab(tab: TabId) {
    const currentTab = activeTabRef.current;
    if (tab === currentTab) return;
    const currentFamily = currentTab === "hydrate" ? "hydrate" : "legacy";
    const nextFamily = tab === "hydrate" ? "hydrate" : "legacy";
    if (currentFamily !== nextFamily) {
      analyzeGenerationRef.current += 1;
      analyzeAbortRef.current?.abort();
      analyzeAbortRef.current = null;
      setIsAnalyzing(false);
    }
    activeTabRef.current = tab;
    setChartViewMode("single");
    dispatchOverlaySelection({ type: "reset" });
    setActiveChartId("");
    setOpenMenu(null);
    setActiveTab(tab);
  }

  function handleSetChartViewMode(mode: ChartViewMode) {
    setDismissedWarningIds((current) => {
      const next = new Set(
        [...current].filter((warningId) => !warningId.includes(":overlay:")),
      );
      return next.size === current.size ? current : next;
    });
    setChartViewMode(mode);
    if (mode === "single") {
      const selectedChart = activeCharts.find((chart) =>
        overlaySelectedIds.includes(chart.id),
      );
      if (selectedChart) setActiveChartId(selectedChart.id);
      dispatchOverlaySelection({ type: "clear-warning" });
      return;
    }
    if (mode === "overlay" && overlaySelectedIds.length === 0 && activeChart) {
      dispatchOverlaySelection({ type: "seed", chartId: activeChart.id });
    } else {
      dispatchOverlaySelection({ type: "clear-warning" });
    }
  }

  function handleToggleOverlayChart(chartId: string) {
    setDismissedWarningIds((current) => {
      const next = new Set(
        [...current].filter((warningId) => !warningId.includes(":overlay:")),
      );
      return next.size === current.size ? current : next;
    });
    if (
      overlaySelectedIds.length === 1 &&
      overlaySelectedIds[0] === chartId
    ) {
      const fallbackChart = activeCharts.find((chart) => chart.id !== chartId);
      setActiveChartId(fallbackChart?.id ?? chartId);
      setChartViewMode("single");
      dispatchOverlaySelection({ type: "reset" });
      return;
    }
    dispatchOverlaySelection({ type: "toggle", chartId, charts: activeCharts });
  }

  return (
    <div className="app-shell">
      <input
        id={FILE_INPUT_ID}
        ref={fileInputRef}
        type="file"
        accept={SUPPORTED_FILE_ACCEPT}
        hidden
        onChange={(event) => {
          handleFileInput(event.currentTarget.files?.[0] ?? null);
          event.currentTarget.value = "";
        }}
      />
      {/* ─── Topbar with menu dropdowns ────────────────────────── */}
      <header className="topbar">
        <div className="topbar__left">
          <div className="topbar__brand">
            <span className="topbar__glyph" aria-hidden />
            <span className="topbar__mark">ThermoViz</span>
          </div>

          <div className="topbar__divider" aria-hidden />

          <nav className="menubar" ref={menubarRef} aria-label="Панель управления">
            {menus.map((m) => {
              const isOpen = openMenu === m.id;
              return (
                <div key={m.id} className="menu-wrap">
                  <button
                    className={`menu-btn${isOpen ? " is-open" : ""}${
                      m.status === "ok" ? " is-ready" : ""
                    }`}
                    onClick={() => toggleMenu(m.id)}
                    aria-expanded={isOpen}
                    aria-haspopup="true"
                  >
                    <span className="menu-btn__icon">{m.icon}</span>
                    <span className="menu-btn__label">{m.label}</span>
                    {m.badge}
                    <span className="menu-btn__caret">
                      {isOpen ? <IconChevronUp size={11} /> : <IconChevronDown size={11} />}
                    </span>
                  </button>

                  {isOpen && (
                    <div
                      className={`menu-dropdown${
                        m.dropdownClass ? " " + m.dropdownClass : ""
                      }`}
                      role="dialog"
                    >
                      <div className="menu-dropdown__arrow" aria-hidden />
                      {m.id === "file" && renderFileDropdown()}
                      {m.id === "schema" && renderSchemaDropdown()}
                      {m.id === "setup" && renderSetupDropdown()}
                      {m.id === "plot" && renderPlotDropdown()}
                      {m.id === "experiment" && (
                        <ExperimentDropdown
                          reference={reference}
                          config={experiment}
                          columns={inspection?.columns ?? []}
                          timeColumn={hydrateTimeColumn}
                          columnOverrides={hydrateColumnOverrides}
                          unitOverrides={hydrateUnitOverrides}
                          onChange={handleExperimentChange}
                          onTimeColumnChange={handleHydrateTimeColumnChange}
                          onColumnOverrideChange={handleHydrateColumnOverridesChange}
                          onUnitOverrideChange={handleHydrateUnitOverridesChange}
                        />
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </nav>
        </div>

        <div className="topbar__actions">
          <button
            className="btn btn-analyze"
            disabled={
              !selectedFile ||
              !inspection ||
              isInspecting ||
              isAnalyzing ||
              Boolean(analysisConfigurationError) ||
              (activeTab === "hydrate"
                ? !experiment.installation || !experiment.method
                : !setup || !plotSettings)
            }
            onClick={handleAnalyze}
            title={
              analysisConfigurationError || `Построить графики (${modKey}+Enter)`
            }
          >
            {isAnalyzing ? (
              <>
                <span className="spinner" />
                Расчёт…
              </>
            ) : (
              <>
                Построить
                <kbd>{modKey}⏎</kbd>
              </>
            )}
          </button>

          <button
            className="btn btn-ghost btn-icon"
            onClick={toggleTheme}
            title={`Тема: ${theme === "dark" ? "тёмная" : "светлая"}  (${modKey}+D)`}
            aria-label="Переключить тему"
          >
            {theme === "dark" ? <IconSun size={15} /> : <IconMoon size={15} />}
          </button>
        </div>
      </header>

      {/* ─── Workspace ──────────────────────────────────────────── */}
      <main className="workspace">
        <div className="meta-bar">
          <div className="tab-group">
            <button
              className={`tab-btn${activeTab === "hydrate" ? " is-active" : ""}`}
              onClick={() => handleSelectTab("hydrate")}
            >
              Гидратообразование
            </button>
            <button
              className={`tab-btn${activeTab === "data" ? " is-active" : ""}`}
              onClick={() => handleSelectTab("data")}
            >
              Данные
            </button>
            <button
              className={`tab-btn${activeTab === "solubility" ? " is-active" : ""}`}
              onClick={() => handleSelectTab("solubility")}
            >
              Растворимость CO₂
            </button>
          </div>

          {activeCharts.length > 1 && (
            <div className="chart-toolbar">
              <button
                type="button"
                className={`overlay-toggle${isOverlayMode ? " is-active" : ""}`}
                onClick={(event) => {
                  event.preventDefault();
                  handleSetChartViewMode(isOverlayMode ? "single" : "overlay");
                }}
                aria-pressed={isOverlayMode}
                title="Наложить несколько графиков на одно поле"
              >
                <span className="overlay-toggle__icon">
                  <IconChart size={13} />
                </span>
                Наложение
              </button>

              <div
                className={`chart-pills chart-pills--inline${
                  isOverlayMode ? " chart-pills--overlay" : ""
                }`}
              >
                {activeCharts.map((c) => {
                  const isSelected = isOverlayMode
                    ? overlaySelectedIds.includes(c.id)
                    : c.id === activeChartId;
                  return (
                    <button
                      type="button"
                      key={c.id}
                      className={`chart-pill${isSelected ? " is-active" : ""}`}
                      onClick={(event) => {
                        event.preventDefault();
                        if (isOverlayMode) {
                          handleToggleOverlayChart(c.id);
                        } else {
                          setActiveChartId(c.id);
                        }
                      }}
                      title={
                        isOverlayMode
                          ? isSelected
                            ? `Убрать из наложения: ${c.title}`
                            : `Добавить в наложение: ${c.title}`
                          : c.description || c.title
                      }
                      aria-label={
                        isOverlayMode
                          ? isSelected
                            ? `Убрать из наложения: ${c.title}`
                            : `Добавить в наложение: ${c.title}`
                          : c.title
                      }
                      aria-pressed={isSelected}
                    >
                      {isOverlayMode && (
                        <span className="chart-pill__check" aria-hidden>
                          {isSelected ? "✓" : ""}
                        </span>
                      )}
                      {c.title}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {!hasActiveAnalysis && (
            <span className="meta-bar__hint">
              {selectedFile
                ? `нажмите «Построить» или ${modKey}+⏎`
                : "загрузите Excel-файл, чтобы начать"}
            </span>
          )}
        </div>

        {visibleError && (
          <div className="alert alert--error">
            <IconAlert size={14} />
            {visibleError}
          </div>
        )}
        {dismissibleWarnings.map((warning) => (
          <WarningAlert
            key={warning.id}
            message={warning.message}
            onDismiss={() =>
              setDismissedWarningIds((current) => new Set(current).add(warning.id))
            }
          />
        ))}

        {activeTab === "hydrate" && installationAnalysis && (
          <PickingStrip
            markers={markers}
            pickingMode={pickingMode}
            timestampsIso={installationAnalysis.timestamps_iso}
            hours={installationAnalysis.hours}
            onSetPickingMode={setPickingMode}
            onSetMarker={handleSetMarker}
            onResetMarker={handleResetMarker}
            onResetAll={handleResetAllMarkers}
            disabled={!installationAnalysis}
          />
        )}

        {displayedChart ? (
          <div className="chart-stage">
            <Suspense
              fallback={
                <div className="empty-state">
                  <span className="spinner spinner--dark" />
                  <span className="empty-state__text">Загружаю график…</span>
                </div>
              }
            >
              <ChartPanel
                chart={displayedChart}
                theme={theme}
                markers={activeTab === "hydrate" ? markers : undefined}
                pickingMode={activeTab === "hydrate" ? pickingMode : null}
                timestampsIso={
                  activeTab === "hydrate"
                    ? installationAnalysis?.timestamps_iso
                    : undefined
                }
                hours={
                  activeTab === "hydrate"
                    ? installationAnalysis?.hours
                    : undefined
                }
                viewRevision={chartViewRevision}
                uiRevision={chartUiRevision}
                plotSettings={
                  activeTab !== "hydrate" || isOverlayMode
                    ? plotSettings ?? undefined
                    : undefined
                }
                traceSettingsByChartId={
                  isOverlayMode ? overlayChartSettings : undefined
                }
                onPick={activeTab === "hydrate" ? handlePick : undefined}
              />
            </Suspense>
            {isAnalyzing && (
              <div className="chart-panel__overlay">
                <span className="spinner spinner--dark" />
                <span className="chart-panel__overlay-text">Обновляю графики…</span>
              </div>
            )}
          </div>
        ) : (
          <div className="empty-state">
            <div className="empty-state__title">
              {isOverlayMode ? "Выберите графики для наложения" : "Графики ещё не построены"}
            </div>
            <div className="empty-state__text">
              {isOverlayMode
                ? "Отметьте минимум два графика, чтобы показать их на одной координатной сетке."
                : activeTab === "hydrate"
                ? "Выберите файл и установку, нажмите «Построить»."
                : "Выберите Excel-файл и нажмите «Построить»."}
            </div>
          </div>
        )}

        {activeTab === "hydrate" && installationAnalysis && (
          <TransitionPanel
            result={transitionResult}
            isComputing={isComputingTransition}
            error={transitionError}
            markersSet={!!(markers.ini && markers.fin)}
            missingFields={missingFields}
          />
        )}

        {activeTab !== "hydrate" && analysis && analysis.preview_rows.length > 0 && (
          <div className={`data-preview${previewOpen ? " is-open" : ""}`}>
            <div className="data-preview__header">
              <button
                type="button"
                className="data-preview__toggle"
                onClick={() => setPreviewOpen((value) => !value)}
                aria-expanded={previewOpen}
              >
                <span className="data-preview__title-group">
                  {previewOpen ? (
                    <IconChevronDown size={13} />
                  ) : (
                    <IconChevronUp size={13} />
                  )}
                  <span className="data-preview__title">Предпросмотр данных</span>
                  {analysis.filename && (
                    <span className="data-preview__filename">{analysis.filename}</span>
                  )}
                  <span className="data-preview__count">
                    {analysis.preview_rows.length} строк
                  </span>
                </span>
              </button>
              {previewOpen && (
                <button
                  type="button"
                  className="btn btn-ghost btn-primary--sm"
                  onClick={exportPreviewAsCSV}
                >
                  <IconDownload size={13} />
                  Экспорт CSV
                </button>
              )}
            </div>
            {previewOpen && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      {Object.keys(analysis.preview_rows[0]).map((col) => (
                        <th key={col}>{col}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.preview_rows.map((row, i) => (
                      <tr key={i}>
                        {Object.entries(row).map(([col, val]) => (
                          <td key={col}>
                            {typeof val === "number"
                              ? formatPreviewNumber(val)
                              : val}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );

  // ─── Dropdown render helpers ───────────────────────────────

  function renderFileDropdown() {
    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Источник данных</span>
          <span className="dd-header__hint">Excel / CSV / TXT</span>
        </div>

        <label
          htmlFor={FILE_INPUT_ID}
          className={uploadZoneClass}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragover(true);
          }}
          onDragLeave={() => setIsDragover(false)}
          onDrop={handleDrop}
        >
          <span className="upload-zone__title">
            {isInspecting
              ? "Читаю файл…"
              : selectedFile
              ? selectedFile.name
              : "Перетащите таблицу сюда"}
          </span>
          {!selectedFile && !isInspecting && (
            <span className="upload-zone__hint">
              XLSX / XLSM / XLS / CSV / TXT · <kbd>{modKey} O</kbd>
            </span>
          )}
          {inspection && !isInspecting && (
            <span className="upload-zone__hint">
              {inspection.columns.length} колонок · {inspection.preview_rows.length} строк
            </span>
          )}
        </label>

        {inspection && (
          <div className="dd-footnote">
            Найденные колонки:{" "}
            <span className="dd-footnote__strong">
              {inspection.columns.slice(0, 6).join(", ")}
              {inspection.columns.length > 6 && ` +${inspection.columns.length - 6}`}
            </span>
          </div>
        )}
      </div>
    );
  }

  function renderSchemaDropdown() {
    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Схема столбцов</span>
          <span className="dd-header__hint">Какая колонка — время, какие — измерения</span>
        </div>

        <div className="field">
          <label>Столбец времени</label>
          <input
            className="input"
            value={setup?.time_column ?? ""}
            placeholder="Например: Время"
            onChange={(e) => patchSetup({ time_column: e.target.value })}
          />
        </div>

        <div>
          <div className="modal-section-label">Столбцы данных</div>
          <div className="dynamic-list">
            {setup?.data_columns.map((col, i) => {
              const isPressureColumn = looksLikePressureColumn(col.column);
              const normalizedPressureUnit = normalizePressureUnit(col.unit);
              const hasUnknownPressureUnit =
                isPressureColumn && Boolean(col.unit.trim()) && !normalizedPressureUnit;
              const pressureUnitValue = hasUnknownPressureUnit
                ? "__unknown__"
                : normalizedPressureUnit;
              return (
                <div key={`${i}-${col.column}`} className="column-card">
                  <div className="column-card__row">
                    <input
                      className="input"
                      value={col.column}
                      placeholder="Название столбца"
                      onChange={(e) => updateColumn(i, { column: e.target.value })}
                    />
                    {isPressureColumn ? (
                      <select
                        className="input"
                        value={pressureUnitValue}
                        aria-label={`Единица давления для ${col.column || "колонки"}`}
                        onChange={(e) => updateColumn(i, { unit: e.target.value })}
                      >
                        {hasUnknownPressureUnit && (
                          <option value="__unknown__" disabled>
                            Неизвестно: {col.unit}
                          </option>
                        )}
                        <option value="">Как в установке</option>
                        {PRESSURE_SOURCE_UNITS.map((unit) => (
                          <option key={unit} value={unit}>
                            {unit}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        className="input"
                        value={col.unit}
                        placeholder="Единица"
                        onChange={(e) => updateColumn(i, { unit: e.target.value })}
                      />
                    )}
                    <button
                      className="btn btn-danger-ghost"
                      onClick={() => removeColumn(i)}
                      aria-label="Удалить"
                    >
                      <IconTrash size={13} />
                    </button>
                  </div>
                  <label className="toggle">
                    <input
                      type="checkbox"
                      checked={col.required}
                      onChange={(e) => updateColumn(i, { required: e.target.checked })}
                    />
                    Обязательная колонка
                  </label>
                </div>
              );
            })}
          </div>
          <button
            className="btn btn-secondary btn-secondary--full"
            onClick={addColumn}
            disabled={(setup?.data_columns.length ?? 0) >= MAX_LEGACY_DATA_COLUMNS}
            title={
              (setup?.data_columns.length ?? 0) >= MAX_LEGACY_DATA_COLUMNS
                ? `Достигнут лимит: ${MAX_LEGACY_DATA_COLUMNS} столбцов`
                : undefined
            }
          >
            <IconPlus size={13} />
            Добавить столбец
          </button>
        </div>
      </div>
    );
  }

  function renderSetupDropdown() {
    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Параметры установки</span>
          <span className="dd-header__hint">Физические параметры стенда</span>
        </div>

        <div className="field-grid">
          <div className="field">
            <label>Объём сосуда, мл</label>
            <input
              className="input"
              type="number"
              min="0.000001"
              step="any"
              value={setup?.vessel_volume_ml ?? 150}
              onChange={(e) =>
                patchSetup({ vessel_volume_ml: Number(e.target.value) })
              }
            />
          </div>
          <div className="field">
            <label>Объём воды, мл</label>
            <input
              className="input"
              type="number"
              min="0.000001"
              step="any"
              value={setup?.water_volume_ml ?? 100}
              onChange={(e) =>
                patchSetup({ water_volume_ml: Number(e.target.value) })
              }
            />
          </div>
          <div className="field">
            <label>Единица давления в файле</label>
            <select
              className="input"
              value={setup?.pressure_unit ?? "0.1 бар"}
              onChange={(e) => patchSetup({ pressure_unit: e.target.value })}
            >
              {PRESSURE_SOURCE_UNITS.map((unit) => (
                <option key={unit} value={unit}>
                  {unit}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Коэффициент давления</label>
            <input
              className="input"
              type="number"
              min="0.000001"
              step="0.01"
              value={setup?.pressure_coefficient ?? 1}
              onChange={(e) =>
                patchSetup({ pressure_coefficient: Number(e.target.value) })
              }
            />
          </div>
        </div>
      </div>
    );
  }

  function renderPlotDropdown() {
    const showIndividualSettings =
      isOverlayMode &&
      plotSettingsScope === "individual" &&
      plotSettings !== null;

    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Настройки графиков</span>
          <span className="dd-header__hint">Изменения применяются сразу</span>
        </div>

        {isOverlayMode && (
          <div
            className="plot-settings-scope"
            role="group"
            aria-label="Область применения настроек"
          >
            <button
              type="button"
              className={plotSettingsScope === "all" ? "is-active" : ""}
              onClick={() => setPlotSettingsScope("all")}
            >
              Все графики
            </button>
            <button
              type="button"
              className={plotSettingsScope === "individual" ? "is-active" : ""}
              onClick={() => setPlotSettingsScope("individual")}
              disabled={overlaySelectedCharts.length === 0}
            >
              Отдельные графики
            </button>
          </div>
        )}

        {showIndividualSettings ? (
          <OverlayChartSettingsPanel
            charts={overlaySelectedCharts}
            baseSettings={plotSettings}
            overrides={overlayChartSettings}
            onPatch={patchOverlayChartSettings}
            onReset={resetOverlayChartSettings}
          />
        ) : (
          <>
            <div className="field-grid">
              <div className="field">
                <label>Единица давления на графике</label>
                <select
                  className="input"
                  value={plotSettings?.pressure_display_unit ?? "бар"}
                  onChange={(event) =>
                    patchPlotSettings({
                      pressure_display_unit: event.target.value,
                    })
                  }
                >
                  {pressureDisplayOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Прореживание сигнала</label>
                <div className="range-row">
                  <input
                    type="range"
                    min="1"
                    max="50"
                    value={plotSettings?.signal_downsample_factor ?? 1}
                    onChange={(event) =>
                      patchPlotSettings({
                        signal_downsample_factor: Number(event.target.value),
                      })
                    }
                  />
                  <span className="range-row__value">
                    ×{plotSettings?.signal_downsample_factor ?? 1}
                  </span>
                </div>
              </div>
              <div className="field">
                <label>Толщина линии</label>
                <div className="range-row">
                  <input
                    type="range"
                    min="0.5"
                    max="12"
                    step="0.5"
                    value={plotSettings?.line_width ?? 2}
                    onChange={(event) =>
                      patchPlotSettings({
                        line_width: Number(event.target.value),
                      })
                    }
                  />
                  <span className="range-row__value">
                    {plotSettings?.line_width ?? 2} px
                  </span>
                </div>
              </div>
              <div className="field">
                <label>Прозрачность</label>
                <div className="range-row">
                  <input
                    type="range"
                    min="0.1"
                    max="1"
                    step="0.05"
                    value={plotSettings?.line_alpha ?? 1}
                    onChange={(event) =>
                      patchPlotSettings({
                        line_alpha: Number(event.target.value),
                      })
                    }
                  />
                  <span className="range-row__value">
                    {Math.round((plotSettings?.line_alpha ?? 1) * 100)}%
                  </span>
                </div>
              </div>
              <div className="field">
                <label>Размер маркера</label>
                <div className="range-row">
                  <input
                    type="range"
                    min="1"
                    max="24"
                    step="1"
                    value={plotSettings?.marker_size ?? 4}
                    disabled={!plotSettings?.show_markers}
                    onChange={(event) =>
                      patchPlotSettings({
                        marker_size: Number(event.target.value),
                      })
                    }
                  />
                  <span className="range-row__value">
                    {plotSettings?.marker_size ?? 4}
                  </span>
                </div>
              </div>
              <div className="field">
                <label>Форма маркера</label>
                <select
                  className="input"
                  value={plotSettings?.marker_style ?? "o"}
                  disabled={!plotSettings?.show_markers}
                  onChange={(event) =>
                    patchPlotSettings({ marker_style: event.target.value })
                  }
                >
                  {markerStyleOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="toggle-row">
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={plotSettings?.show_markers ?? false}
                  onChange={(event) =>
                    patchPlotSettings({ show_markers: event.target.checked })
                  }
                />
                Показывать маркеры точек
              </label>
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={plotSettings?.show_grid ?? true}
                  onChange={(event) =>
                    patchPlotSettings({ show_grid: event.target.checked })
                  }
                />
                Показывать сетку
              </label>
            </div>
          </>
        )}
      </div>
    );
  }
}

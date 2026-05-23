import {
  useCallback,
  useEffect,
  useMemo,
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
  DataColumn,
  DefaultsResponse,
  ExperimentConfig,
  InspectionResponse,
  InstallationAnalysisResponse,
  Markers,
  PickingMode,
  PlotSettingsPayload,
  ReferenceResponse,
  SetupPayload,
  TransitionResult,
} from "./lib/types";
import { ChartPanel } from "./components/ChartPanel";
import { ExperimentDropdown } from "./components/ExperimentDropdown";
import { PickingStrip } from "./components/PickingStrip";
import { TransitionPanel } from "./components/TransitionPanel";
import { useTheme } from "./lib/theme";

type TabId = "hydrate" | "data" | "solubility";
type MenuId = "file" | "schema" | "setup" | "plot" | "experiment";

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

const pressureDisplayOptions = [
  { value: "setup", label: "Как в установке" },
  { value: "0.1 бар", label: "0.1 бар" },
  { value: "кПа", label: "кПа" },
  { value: "МПа", label: "МПа" },
  { value: "бар", label: "бар" },
  { value: "атм", label: "атм" },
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
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [keys.join(",")];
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
  const [isInspecting, setIsInspecting] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [error, setError] = useState<string>("");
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
  const [markers, setMarkers] = useState<Markers>(EMPTY_MARKERS);
  const [pickingMode, setPickingMode] = useState<PickingMode>(null);
  const [transitionResult, setTransitionResult] =
    useState<TransitionResult | null>(null);
  const [transitionError, setTransitionError] = useState<string>("");
  const [isComputingTransition, setIsComputingTransition] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const menubarRef = useRef<HTMLDivElement>(null);

  const activeCharts = useMemo(() => {
    if (activeTab === "hydrate") return installationAnalysis?.charts ?? [];
    if (activeTab === "data") return analysis?.data_charts ?? [];
    return analysis?.solubility_charts ?? [];
  }, [activeTab, analysis, installationAnalysis]);
  const activeChart =
    activeCharts.find((c) => c.id === activeChartId) ?? activeCharts[0] ?? null;

  useEffect(() => {
    fetchDefaults()
      .then((payload) => {
        setDefaults(payload);
        setSetup(payload.setup);
        setPlotSettings(payload.plot_settings);
      })
      .catch((e) => setError(String(e)));
    fetchReference()
      .then(setReference)
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!activeCharts.length) return;
    if (!activeCharts.some((c) => c.id === activeChartId)) {
      setActiveChartId(activeCharts[0].id);
    }
  }, [activeCharts, activeChartId]);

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

  const processFile = useCallback(async (file: File) => {
    setSelectedFile(file);
    setInspection(null);
    setAnalysis(null);
    setInstallationAnalysis(null);
    setMarkers(EMPTY_MARKERS);
    setPickingMode(null);
    setTransitionResult(null);
    setTransitionError("");
    setError("");
    setIsInspecting(true);
    try {
      const inspected = await inspectFile(file);
      setInspection(inspected);
      setHydrateTimeColumn(inspected.suggested_time_column ?? null);
      setHydrateColumnOverrides({});
      setSetup((cur) => {
        if (!cur) return cur;
        return {
          ...cur,
          time_column: inspected.suggested_time_column ?? cur.time_column,
          data_columns:
            inspected.suggested_data_columns.length > 0
              ? inspected.suggested_data_columns
              : cur.data_columns,
        };
      });
    } catch (e) {
      setError(String(e));
    } finally {
      setIsInspecting(false);
    }
  }, []);

  function handleFileInput(file: File | null) {
    if (file) processFile(file);
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    setIsDragover(false);
    const file = e.dataTransfer.files[0];
    if (file && /\.(xlsx|xls|csv|txt)$/i.test(file.name)) {
      processFile(file);
    }
  }

  const handleAnalyze = useCallback(async () => {
    if (!selectedFile) {
      setError("Сначала выберите файл.");
      return;
    }
    setIsAnalyzing(true);
    setError("");
    setOpenMenu(null);

    if (activeTab === "hydrate") {
      if (!experiment.installation) {
        setError("Выберите установку в меню «Эксперимент».");
        setIsAnalyzing(false);
        return;
      }
      try {
        const result = await analyzeInstallation(
          selectedFile,
          experiment.installation,
          hydrateTimeColumn,
          hydrateColumnOverrides,
        );
        setInstallationAnalysis(result);
        setMarkers(EMPTY_MARKERS);
        setTransitionResult(null);
        setTransitionError("");
        setActiveChartId((cur) => cur || result.charts[0]?.id || "");
      } catch (e) {
        setError(String(e));
      } finally {
        setIsAnalyzing(false);
      }
      return;
    }

    if (!setup || !plotSettings) {
      setError("Сначала выберите файл и проверьте схему.");
      setIsAnalyzing(false);
      return;
    }
    try {
      const result = await analyzeFile(selectedFile, setup, plotSettings);
      setAnalysis(result);
      setActiveChartId((cur) => cur || result.data_charts[0]?.id || "");
    } catch (e) {
      setError(String(e));
    } finally {
      setIsAnalyzing(false);
    }
  }, [
    activeTab,
    experiment.installation,
    hydrateColumnOverrides,
    hydrateTimeColumn,
    selectedFile,
    setup,
    plotSettings,
  ]);

  // ─── Auto-compute §7 when both markers & required config are ready ──

  // Build a human-readable list of fields still missing for the §7 calculation.
  // Only populated after an installation analysis exists (user already uploaded & plotted).
  const missingFields: string[] = installationAnalysis
    ? [
        !experiment.gas && "Газ",
        !experiment.method && "Методика",
        experiment.reactor_volume_m3 === null && "Объём реактора, м³",
        experiment.stoichiometric_number === null && "Стехиометрия N",
        experiment.m_s_g === null && "Масса раствора mₛ, г",
        experiment.m_g_g === null && "Масса газа mg, г",
      ].filter(Boolean) as string[]
    : [];

  const isExperimentReady =
    experiment.installation !== null &&
    experiment.gas !== null &&
    experiment.method !== null &&
    experiment.reactor_volume_m3 !== null &&
    experiment.stoichiometric_number !== null &&
    experiment.m_s_g !== null &&
    experiment.m_g_g !== null;

  useEffect(() => {
    if (
      !installationAnalysis ||
      !markers.ini ||
      !markers.fin ||
      !isExperimentReady
    ) {
      return;
    }
    let cancelled = false;
    setIsComputingTransition(true);
    setTransitionError("");
    computeTransition(
      installationAnalysis.file_token,
      experiment,
      { timestamp_iso: markers.ini },
      { timestamp_iso: markers.fin },
    )
      .then((res) => {
        if (cancelled) return;
        setTransitionResult(res);
      })
      .catch((e) => {
        if (cancelled) return;
        setTransitionError(String(e));
        setTransitionResult(null);
      })
      .finally(() => {
        if (!cancelled) setIsComputingTransition(false);
      });
    return () => {
      cancelled = true;
    };
  }, [installationAnalysis, markers, experiment, isExperimentReady]);

  const handlePick = useCallback(
    (timestampIso: string) => {
      if (!pickingMode) return;
      setMarkers((cur) => ({ ...cur, [pickingMode]: timestampIso }));
      setPickingMode(null);
    },
    [pickingMode],
  );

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
      }
      setExperiment((cur) => ({ ...cur, ...patch }));
      setTransitionResult(null);
      setTransitionError("");
    },
    [experiment.installation],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "o") {
        e.preventDefault();
        fileInputRef.current?.click();
      } else if (mod && e.key === "Enter" && selectedFile && !isAnalyzing) {
        e.preventDefault();
        handleAnalyze();
      } else if (mod && e.key.toLowerCase() === "d") {
        e.preventDefault();
        toggleTheme();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [selectedFile, isAnalyzing, handleAnalyze, toggleTheme]);

  function updateColumn(index: number, patch: Partial<DataColumn>) {
    if (!setup) return;
    setSetup({
      ...setup,
      data_columns: setup.data_columns.map((c, i) => (i === index ? { ...c, ...patch } : c)),
    });
  }

  function addColumn() {
    if (!setup) return;
    setSetup({
      ...setup,
      data_columns: [...setup.data_columns, { column: "", unit: "", required: true }],
    });
  }

  function removeColumn(index: number) {
    if (!setup) return;
    setSetup({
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

  return (
    <div className="app-shell">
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
                          onChange={handleExperimentChange}
                          onTimeColumnChange={setHydrateTimeColumn}
                          onColumnOverrideChange={setHydrateColumnOverrides}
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
              isAnalyzing ||
              (activeTab === "hydrate"
                ? !experiment.installation
                : !setup || !plotSettings)
            }
            onClick={handleAnalyze}
            title={`Построить графики (${modKey}+Enter)`}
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
              onClick={() => setActiveTab("hydrate")}
            >
              Гидратообразование
            </button>
            <button
              className={`tab-btn${activeTab === "data" ? " is-active" : ""}`}
              onClick={() => setActiveTab("data")}
            >
              Данные
            </button>
            <button
              className={`tab-btn${activeTab === "solubility" ? " is-active" : ""}`}
              onClick={() => setActiveTab("solubility")}
            >
              Растворимость CO₂
            </button>
          </div>

          {activeCharts.length > 1 && (
            <div className="chart-pills chart-pills--inline">
              {activeCharts.map((c) => (
                <button
                  key={c.id}
                  className={`chart-pill${c.id === activeChartId ? " is-active" : ""}`}
                  onClick={() => setActiveChartId(c.id)}
                  title={c.description || c.title}
                >
                  {c.title}
                </button>
              ))}
            </div>
          )}

          {!analysis && (
            <span className="meta-bar__hint">
              {selectedFile
                ? `нажмите «Построить» или ${modKey}+⏎`
                : "загрузите Excel-файл, чтобы начать"}
            </span>
          )}
        </div>

        {error && (
          <div className="alert alert--error">
            <IconAlert size={14} />
            {error}
          </div>
        )}
        {analysis?.warnings.map((w) => (
          <div className="alert alert--warning" key={w}>
            <IconAlert size={14} />
            {w}
          </div>
        ))}

        {activeTab === "hydrate" && installationAnalysis && (
          <PickingStrip
            markers={markers}
            pickingMode={pickingMode}
            onSetPickingMode={setPickingMode}
            onResetMarker={handleResetMarker}
            onResetAll={handleResetAllMarkers}
            disabled={!installationAnalysis}
          />
        )}

        {activeChart ? (
          <div className="chart-stage">
            <ChartPanel
              chart={activeChart}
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
              onPick={activeTab === "hydrate" ? handlePick : undefined}
            />
            {isAnalyzing && (
              <div className="chart-panel__overlay">
                <span className="spinner spinner--dark" />
                <span className="chart-panel__overlay-text">Обновляю графики…</span>
              </div>
            )}
          </div>
        ) : (
          <div className="empty-state">
            <div className="empty-state__title">Графики ещё не построены</div>
            <div className="empty-state__text">
              {activeTab === "hydrate"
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
            <button
              className="data-preview__header"
              onClick={() => setPreviewOpen((v) => !v)}
              aria-expanded={previewOpen}
            >
              <div className="data-preview__title-group">
                {previewOpen ? <IconChevronDown size={13} /> : <IconChevronUp size={13} />}
                <span className="data-preview__title">Предпросмотр данных</span>
                {analysis.filename && (
                  <span className="data-preview__filename">{analysis.filename}</span>
                )}
                <span className="data-preview__count">
                  {analysis.preview_rows.length} строк
                </span>
              </div>
              {previewOpen && (
                <button
                  className="btn btn-ghost btn-primary--sm"
                  onClick={(e) => {
                    e.stopPropagation();
                    exportPreviewAsCSV();
                  }}
                >
                  <IconDownload size={13} />
                  Экспорт CSV
                </button>
              )}
            </button>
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
                          <td key={col}>{typeof val === "number" ? val.toFixed(4) : val}</td>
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
          <span className="dd-header__hint">Excel (.xlsx, .xls)</span>
        </div>

        <label
          className={uploadZoneClass}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragover(true);
          }}
          onDragLeave={() => setIsDragover(false)}
          onDrop={handleDrop}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".xlsx,.xls,.csv,.txt"
            onChange={(e) => handleFileInput(e.target.files?.[0] ?? null)}
          />
          <span className="upload-zone__title">
            {isInspecting
              ? "Читаю файл…"
              : selectedFile
              ? selectedFile.name
              : "Перетащите таблицу сюда"}
          </span>
          {!selectedFile && !isInspecting && (
            <span className="upload-zone__hint">
              Excel/CSV · <kbd>{modKey} O</kbd>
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
            onChange={(e) => setup && setSetup({ ...setup, time_column: e.target.value })}
          />
        </div>

        <div>
          <div className="modal-section-label">Столбцы данных</div>
          <div className="dynamic-list">
            {setup?.data_columns.map((col, i) => (
              <div key={`${i}-${col.column}`} className="column-card">
                <div className="column-card__row">
                  <input
                    className="input"
                    value={col.column}
                    placeholder="Название столбца"
                    onChange={(e) => updateColumn(i, { column: e.target.value })}
                  />
                  <input
                    className="input"
                    value={col.unit}
                    placeholder="Единица"
                    onChange={(e) => updateColumn(i, { unit: e.target.value })}
                  />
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
            ))}
          </div>
          <button className="btn btn-secondary btn-secondary--full" onClick={addColumn}>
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
              value={setup?.vessel_volume_ml ?? 150}
              onChange={(e) =>
                setup && setSetup({ ...setup, vessel_volume_ml: Number(e.target.value) })
              }
            />
          </div>
          <div className="field">
            <label>Объём воды, мл</label>
            <input
              className="input"
              type="number"
              value={setup?.water_volume_ml ?? 100}
              onChange={(e) =>
                setup && setSetup({ ...setup, water_volume_ml: Number(e.target.value) })
              }
            />
          </div>
          <div className="field">
            <label>Единица давления в файле</label>
            <input
              className="input"
              value={setup?.pressure_unit ?? "0.1 бар"}
              onChange={(e) => setup && setSetup({ ...setup, pressure_unit: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Коэффициент давления</label>
            <input
              className="input"
              type="number"
              step="0.01"
              value={setup?.pressure_coefficient ?? 1}
              onChange={(e) =>
                setup && setSetup({ ...setup, pressure_coefficient: Number(e.target.value) })
              }
            />
          </div>
        </div>
      </div>
    );
  }

  function renderPlotDropdown() {
    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Отображение графиков</span>
          <span className="dd-header__hint">Линии, оси, единицы</span>
        </div>

        <div className="field-grid">
          <div className="field">
            <label>Единица давления на графике</label>
            <select
              className="input"
              value={plotSettings?.pressure_display_unit ?? "бар"}
              onChange={(e) =>
                plotSettings &&
                setPlotSettings({ ...plotSettings, pressure_display_unit: e.target.value })
              }
            >
              {pressureDisplayOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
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
                onChange={(e) =>
                  plotSettings &&
                  setPlotSettings({
                    ...plotSettings,
                    signal_downsample_factor: Number(e.target.value),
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
                max="6"
                step="0.5"
                value={plotSettings?.line_width ?? 2}
                onChange={(e) =>
                  plotSettings &&
                  setPlotSettings({ ...plotSettings, line_width: Number(e.target.value) })
                }
              />
              <span className="range-row__value">{plotSettings?.line_width ?? 2} px</span>
            </div>
          </div>
          <div className="field">
            <label>Размер маркера</label>
            <div className="range-row">
              <input
                type="range"
                min="1"
                max="12"
                step="1"
                value={plotSettings?.marker_size ?? 4}
                onChange={(e) =>
                  plotSettings &&
                  setPlotSettings({ ...plotSettings, marker_size: Number(e.target.value) })
                }
              />
              <span className="range-row__value">{plotSettings?.marker_size ?? 4}</span>
            </div>
          </div>
        </div>

        <div className="toggle-row">
          <label className="toggle">
            <input
              type="checkbox"
              checked={plotSettings?.show_markers ?? false}
              onChange={(e) =>
                plotSettings &&
                setPlotSettings({ ...plotSettings, show_markers: e.target.checked })
              }
            />
            Показывать маркеры точек
          </label>
          <label className="toggle">
            <input
              type="checkbox"
              checked={plotSettings?.show_grid ?? true}
              onChange={(e) =>
                plotSettings && setPlotSettings({ ...plotSettings, show_grid: e.target.checked })
              }
            />
            Показывать сетку
          </label>
        </div>
      </div>
    );
  }
}

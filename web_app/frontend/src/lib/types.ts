export type DataColumn = {
  column: string;
  unit: string;
  required: boolean;
};

export type SetupPayload = {
  name: string;
  pressure_unit: string;
  pressure_coefficient: number;
  vessel_volume_ml: number;
  water_volume_ml: number;
  time_column: string;
  data_columns: DataColumn[];
};

export type PlotSettingsPayload = {
  line_width: number;
  line_alpha: number;
  show_markers: boolean;
  marker_size: number;
  marker_style: string;
  show_grid: boolean;
  grid_alpha: number;
  pressure_display_unit: string;
  signal_downsample_factor: number;
};

export type ChartVisualSettings = Pick<
  PlotSettingsPayload,
  | "line_width"
  | "line_alpha"
  | "show_markers"
  | "marker_size"
  | "marker_style"
>;

export type ChartVisualSettingsOverrides = Record<
  string,
  Partial<ChartVisualSettings>
>;

export type ChartSpec = {
  id: string;
  title: string;
  description: string;
  traces: any[];
  layout: Record<string, any>;
  role?: string | null;
};

export type InspectionResponse = {
  filename: string;
  columns: string[];
  preview_rows: Record<string, string | number | null>[];
  suggested_time_column: string | null;
  suggested_data_columns: DataColumn[];
};

export type AnalysisResponse = {
  filename: string;
  metadata: Record<string, string>;
  columns: string[];
  units: Record<string, string>;
  row_count: number;
  time_range: { start: number; end: number };
  setup: SetupPayload;
  plot_settings: PlotSettingsPayload;
  data_charts: ChartSpec[];
  solubility_charts: ChartSpec[];
  preview_rows: Record<string, number>[];
  warnings: string[];
};

export type DefaultsResponse = {
  time_column: string;
  data_columns: DataColumn[];
  plot_settings: PlotSettingsPayload;
  setup: SetupPayload;
};

// ─── Reference (ТЗ §1–§4) ────────────────────────────────────────

export type ChannelSpec = {
  role: string;
  label: string;
  default_column: string;
  default_unit: string;
  required: boolean;
};

export type MethodInfo = {
  key: string;
  label: string;
  status: string;
  description: string;
};

export type InstallationInfo = {
  key: string;
  label: string;
  default_volume_m3: number;
  channels: ChannelSpec[];
  methods: MethodInfo[];
};

export type GasComponentInfo = {
  key: string;
  label: string;
  molar_mass: number;
  hydrate_structure?: string | null;
  default_stoichiometric_number?: number | null;
};

export type GasInfo = {
  key: string;
  label: string;
  molar_mass: number;
  is_mixture: boolean;
  hydrate_structure?: string | null;
  default_stoichiometric_number?: number | null;
  components: GasComponentInfo[];
  default_fraction_a: number | null;
};

export type ElectrolyteInfo = {
  key: string;
  label: string;
  density_kg_m3: number;
  molar_mass_kg_mol: number;
};

export type PromoterInfo = {
  key: string;
  label: string;
};

export type ReferenceResponse = {
  installations: InstallationInfo[];
  gases: GasInfo[];
  electrolytes: ElectrolyteInfo[];
  promoters: PromoterInfo[];
  water_density_kg_m3: number;
};

// ─── Experiment config (ТЗ §1–§7) ────────────────────────────────

export type ExperimentConfig = {
  installation: string | null;
  gas: string | null;
  gas_fraction_a: number | null;
  promoter: string | null;
  electrolyte: string | null;
  electrolyte_mass_fraction: number | null;
  method: string | null;
  reactor_volume_m3: number | null;
  stoichiometric_number: number | null;
  m_s_g: number | null;
  m_g_g: number | null;
};

// ─── Installation analysis (POST /api/installations/analyze) ────

export type InstallationAnalysisResponse = {
  filename: string;
  installation_key: string;
  installation_label: string;
  file_token: string;
  timestamps_iso: string[];
  hours: number[];
  row_count: number;
  charts: ChartSpec[];
  metadata: Record<string, string>;
  warnings: string[];
};

// ─── Transition (POST /api/transition, ТЗ §7) ───────────────────

export type MarkerPoint = {
  timestamp_iso: string;
  pressure_kpa?: number | null;
  temperature_c?: number | null;
};

export type TransitionResult = {
  M_s_kg: number;
  M_g_kg: number;
  P_ini_Pa: number;
  P_fin_Pa: number;
  T_ini_K: number;
  T_fin_K: number;
  delta_P_Pa: number;
  delta_T_K: number;
  density_solution_kg_m3: number;
  molar_mass_gas_kg_mol: number;
  molar_mass_solution_kg_mol: number;
  V_s_m3: number;
  V_g_m3: number;
  delta_m_kg: number;
  K_coef: number;
  m_h_kg: number;
  K_g_percent: number;
  K_s_percent: number;
  warnings: string[];
};

export type PickingMode = "ini" | "fin" | null;

export type Markers = {
  ini: string | null;
  fin: string | null;
};

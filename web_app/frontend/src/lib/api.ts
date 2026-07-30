import type {
  AnalysisResponse,
  DefaultsResponse,
  ExperimentConfig,
  InspectionResponse,
  InstallationAnalysisResponse,
  MarkerPoint,
  PlotSettingsPayload,
  ReferenceResponse,
  SetupPayload,
  TransitionResult,
} from "./types";

const API_BASE = (import.meta.env?.VITE_API_BASE ?? "")
  .trim()
  .replace(/\/+$/, "");

export async function fetchDefaults(): Promise<DefaultsResponse> {
  const response = await fetch(`${API_BASE}/api/defaults`);
  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  return response.json();
}

export async function inspectFile(
  file: File,
  signal?: AbortSignal,
): Promise<InspectionResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_BASE}/api/files/inspect`, {
    method: "POST",
    body: formData,
    signal,
  });

  if (!response.ok) {
    throw new Error(await extractError(response));
  }

  return response.json();
}

export async function analyzeFile(
  file: File,
  setup: SetupPayload,
  plotSettings: PlotSettingsPayload,
  signal?: AbortSignal,
): Promise<AnalysisResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("setup", JSON.stringify(setup));
  formData.append("plot_settings", JSON.stringify(plotSettings));

  const response = await fetch(`${API_BASE}/api/analyze`, {
    method: "POST",
    body: formData,
    signal,
  });

  if (!response.ok) {
    throw new Error(await extractError(response));
  }

  return response.json();
}

export async function fetchReference(): Promise<ReferenceResponse> {
  const response = await fetch(`${API_BASE}/api/reference`);
  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  return response.json();
}

export async function analyzeInstallation(
  file: File,
  installation: string,
  timeColumn?: string | null,
  columnOverrides?: Record<string, string>,
  unitOverrides?: Record<string, string>,
  signal?: AbortSignal,
): Promise<InstallationAnalysisResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append(
    "request",
    JSON.stringify({
      installation,
      time_column: timeColumn ?? null,
      column_overrides: columnOverrides ?? {},
      unit_overrides: unitOverrides ?? {},
    }),
  );

  const response = await fetch(`${API_BASE}/api/installations/analyze`, {
    method: "POST",
    body: formData,
    signal,
  });

  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  return response.json();
}

export async function computeTransition(
  fileToken: string,
  config: ExperimentConfig,
  markerInitial: MarkerPoint,
  markerFinal: MarkerPoint,
  signal?: AbortSignal,
): Promise<TransitionResult> {
  const response = await fetch(`${API_BASE}/api/transition`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      file_token: fileToken,
      config,
      marker_initial: markerInitial,
      marker_final: markerFinal,
    }),
  });

  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  return response.json();
}

async function extractError(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail?: unknown }).detail
        : body;
    return formatErrorDetail(detail) || `Ошибка сервера (${response.status}).`;
  } catch {
    return `Ошибка сервера (${response.status}).`;
  }
}

function formatErrorDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map(formatValidationIssue)
      .filter(Boolean)
      .join("; ");
  }
  if (detail && typeof detail === "object") {
    const record = detail as Record<string, unknown>;
    if (typeof record.message === "string") return record.message;
    if (typeof record.msg === "string") return formatValidationIssue(record);
  }
  return "";
}

function formatValidationIssue(issue: unknown): string {
  if (typeof issue === "string") return issue;
  if (!issue || typeof issue !== "object") return "";
  const record = issue as Record<string, unknown>;
  const message =
    typeof record.msg === "string"
      ? record.msg
      : typeof record.message === "string"
        ? record.message
        : "";
  if (!message) return "";
  const location = Array.isArray(record.loc)
    ? record.loc
        .filter((part) => part !== "body")
        .map(String)
        .join(" → ")
    : "";
  return location ? `${location}: ${message}` : message;
}

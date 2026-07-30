import type { PlotSettingsPayload, SetupPayload } from "./types";

export const MAX_LEGACY_DATA_COLUMNS = 256;

export const PRESSURE_SOURCE_UNITS = [
  "0.1 бар",
  "бар",
  "кПа",
  "МПа",
  "Па",
  "атм",
  "psi",
  "мм рт. ст.",
] as const;

const PRESSURE_UNIT_ALIASES: Readonly<Record<string, string>> = {
  "кпа": "кПа",
  "kpa": "кПа",
  "0.1 бар": "0.1 бар",
  "0,1 бар": "0.1 бар",
  "0.1 bar": "0.1 бар",
  "0,1 bar": "0.1 бар",
  "десятые бара": "0.1 бар",
  "bar*10": "0.1 бар",
  "bar×10": "0.1 бар",
  "бар*10": "0.1 бар",
  "бар×10": "0.1 бар",
  "mpa": "МПа",
  "мпа": "МПа",
  "бар": "бар",
  "bar": "бар",
  "атм": "атм",
  "atm": "атм",
  "атмосфера": "атм",
  "atmosphere": "атм",
  "па": "Па",
  "pa": "Па",
  "pascal": "Па",
  "паскаль": "Па",
  "psi": "psi",
  "мм рт. ст.": "мм рт. ст.",
  "мм рт.ст.": "мм рт. ст.",
  "мм.рт.ст.": "мм рт. ст.",
  "мм рт ст": "мм рт. ст.",
  "mmhg": "мм рт. ст.",
  "torr": "мм рт. ст.",
};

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

/**
 * JavaScript has no native Unicode casefold operation. Lowercasing plus the
 * two multi-code-point/special folds below covers ASCII, Cyrillic and the
 * common Unicode cases that differ from `toLowerCase`, matching the backend's
 * `str.casefold()` for practical spreadsheet column names.
 */
export function caseFoldColumnName(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replaceAll("ß", "ss")
    .replaceAll("ς", "σ");
}

export function looksLikePressureColumn(column: string): boolean {
  const normalized = caseFoldColumnName(column);
  return normalized.includes("давлен") || normalized.includes("pressure");
}

export function normalizePressureUnit(unit: string | null | undefined): string {
  const normalized = String(unit ?? "").trim();
  if (!normalized) return "";
  return PRESSURE_UNIT_ALIASES[normalized.toLowerCase()] ?? "";
}

export function validateLegacySettings(
  setup: SetupPayload,
  plotSettings: PlotSettingsPayload,
): string {
  const timeColumn = setup.time_column.trim();
  if (!timeColumn) return "Укажите столбец времени.";
  if (setup.data_columns.length === 0) {
    return "Добавьте хотя бы один столбец данных.";
  }
  if (setup.data_columns.length > MAX_LEGACY_DATA_COLUMNS) {
    return `Можно настроить не больше ${MAX_LEGACY_DATA_COLUMNS} столбцов данных.`;
  }
  if (setup.data_columns.some((column) => !column.column.trim())) {
    return "У каждого столбца данных должно быть название.";
  }

  const timeColumnKey = caseFoldColumnName(timeColumn);
  const seenColumns = new Set<string>();
  for (const dataColumn of setup.data_columns) {
    const columnName = dataColumn.column.trim();
    const columnKey = caseFoldColumnName(columnName);
    if (columnKey === timeColumnKey) {
      return "Столбец времени нельзя одновременно использовать как столбец данных.";
    }
    if (seenColumns.has(columnKey)) {
      return "Названия столбцов данных не должны повторяться без учёта регистра.";
    }
    seenColumns.add(columnKey);

    const unit = dataColumn.unit.trim();
    if (
      unit &&
      looksLikePressureColumn(columnName) &&
      !normalizePressureUnit(unit)
    ) {
      return `Неизвестная единица давления «${unit}» для колонки «${columnName}».`;
    }
  }

  if (!normalizePressureUnit(setup.pressure_unit)) {
    return "Выберите поддерживаемую единицу давления в файле.";
  }
  if (
    plotSettings.pressure_display_unit.trim().toLowerCase() !== "setup" &&
    !normalizePressureUnit(plotSettings.pressure_display_unit)
  ) {
    return "Выберите поддерживаемую единицу отображения давления.";
  }
  if (!isPositiveFinite(setup.vessel_volume_ml)) {
    return "Объём сосуда должен быть положительным числом.";
  }
  if (!isPositiveFinite(setup.water_volume_ml)) {
    return "Объём воды должен быть положительным числом.";
  }
  if (setup.water_volume_ml >= setup.vessel_volume_ml) {
    return "Для расчёта растворимости объём воды должен быть меньше объёма сосуда.";
  }
  if (!isPositiveFinite(setup.pressure_coefficient)) {
    return "Коэффициент давления должен быть положительным числом.";
  }
  if (
    !isPositiveFinite(plotSettings.line_width) ||
    !isPositiveFinite(plotSettings.marker_size) ||
    !Number.isInteger(plotSettings.signal_downsample_factor) ||
    plotSettings.signal_downsample_factor < 1 ||
    !isUnitFraction(plotSettings.line_alpha) ||
    !isUnitFraction(plotSettings.grid_alpha)
  ) {
    return "Проверьте числовые параметры отображения графиков.";
  }
  return "";
}

/** Keep the shortest lossless JSON number representation used by JavaScript. */
export function formatPreviewNumber(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (Object.is(value, -0)) return "0";
  return String(value);
}

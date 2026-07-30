import type { TransitionResult } from "../lib/types";

type Props = {
  result: TransitionResult | null;
  isComputing: boolean;
  error: string;
  /** True when both ini & fin markers have been set by the user. */
  markersSet?: boolean;
  /** List of human-readable field names that are still null/missing. */
  missingFields?: string[];
};

function fmt(value: number, digits = 3): string {
  if (!Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs !== 0 && (abs < 1e-3 || abs >= 1e6)) {
    return value.toExponential(2);
  }
  return value.toFixed(digits);
}

const intermediateRows: Array<{
  label: string;
  key: keyof TransitionResult;
  unit: string;
  digits?: number;
}> = [
  { label: "Mₛ — масса раствора", key: "M_s_kg", unit: "кг", digits: 4 },
  { label: "M_g — масса газа", key: "M_g_kg", unit: "кг", digits: 4 },
  { label: "ρ раствора", key: "density_solution_kg_m3", unit: "кг/м³", digits: 1 },
  { label: "Vₛ — объём раствора", key: "V_s_m3", unit: "м³", digits: 6 },
  { label: "V_g — объём газа", key: "V_g_m3", unit: "м³", digits: 6 },
  { label: "P_ini", key: "P_ini_Pa", unit: "Па", digits: 0 },
  { label: "P_fin", key: "P_fin_Pa", unit: "Па", digits: 0 },
  { label: "ΔP", key: "delta_P_Pa", unit: "Па", digits: 0 },
  { label: "T_ini", key: "T_ini_K", unit: "K", digits: 2 },
  { label: "T_fin", key: "T_fin_K", unit: "K", digits: 2 },
  { label: "ΔT", key: "delta_T_K", unit: "K", digits: 2 },
  { label: "μ газа", key: "molar_mass_gas_kg_mol", unit: "кг/моль", digits: 5 },
  { label: "μ раствора", key: "molar_mass_solution_kg_mol", unit: "кг/моль", digits: 5 },
  { label: "Δm — расход газа", key: "delta_m_kg", unit: "кг", digits: 5 },
  { label: "K — коэффициент", key: "K_coef", unit: "—", digits: 4 },
  { label: "m_h — масса гидрата", key: "m_h_kg", unit: "кг", digits: 5 },
];

/**
 * Display block for ТЗ §7 results: K_g/K_s headlined, all intermediates
 * laid out as a definition list. Empty state when no result yet.
 */
export function TransitionPanel({
  result,
  isComputing,
  error,
  markersSet,
  missingFields,
}: Props) {
  if (error) {
    return (
      <div className="transition-panel">
        <div className="transition-panel__header">
          <span className="transition-panel__title">Результаты §7</span>
        </div>
        <div className="transition-panel__error">{error}</div>
      </div>
    );
  }

  if (!result) {
    // Markers set but experiment config incomplete → show what's missing
    const needsFields = markersSet && missingFields && missingFields.length > 0;

    return (
      <div className="transition-panel">
        <div className="transition-panel__header">
          <span className="transition-panel__title">Результаты §7</span>
          <span className="transition-panel__hint">
            {isComputing
              ? "Считаю…"
              : needsFields
              ? "Маркеры установлены — осталось заполнить параметры эксперимента"
              : "Выберите начало и конец на графике, заполните параметры эксперимента"}
          </span>
        </div>
        {needsFields && (
          <div className="transition-panel__missing">
            <span className="transition-panel__missing-label">
              Не заполнено:
            </span>
            <ul className="transition-panel__missing-list">
              {missingFields!.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="transition-panel">
      <div className="transition-panel__header">
        <span className="transition-panel__title">Результаты §7</span>
        {isComputing && (
          <span className="transition-panel__hint">Пересчитываю…</span>
        )}
      </div>

      <div className="transition-panel__highlights">
        <div className="kpi-card kpi-card--gas">
          <span className="kpi-card__label">Kg — степень по газу</span>
          <span className="kpi-card__value">
            {fmt(result.K_g_percent, 2)}
            <span className="kpi-card__unit">%</span>
          </span>
        </div>
        <div className="kpi-card kpi-card--solution">
          <span className="kpi-card__label">Kₛ — степень по раствору</span>
          <span className="kpi-card__value">
            {fmt(result.K_s_percent, 2)}
            <span className="kpi-card__unit">%</span>
          </span>
        </div>
      </div>

      {result.warnings.length > 0 && (
        <ul className="transition-panel__warnings">
          {result.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}

      <div className="transition-panel__details">
        <div className="transition-panel__details-title">
          Промежуточные величины §7.3–§7.16
        </div>
        <dl className="transition-grid">
          {intermediateRows.map((row) => (
            <div className="transition-grid__row" key={row.key}>
              <dt>{row.label}</dt>
              <dd>
                <span className="transition-grid__value">
                  {fmt(result[row.key] as number, row.digits ?? 3)}
                </span>
                <span className="transition-grid__unit">{row.unit}</span>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

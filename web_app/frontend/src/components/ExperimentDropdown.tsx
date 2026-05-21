import type { ExperimentConfig, ReferenceResponse } from "../lib/types";

type Props = {
  reference: ReferenceResponse | null;
  config: ExperimentConfig;
  columns: string[];
  timeColumn: string | null;
  columnOverrides: Record<string, string>;
  onChange: (patch: Partial<ExperimentConfig>) => void;
  onTimeColumnChange: (value: string | null) => void;
  onColumnOverrideChange: (next: Record<string, string>) => void;
};

/** Cascading config form for ТЗ §1–§7: installation, gas, solution, masses. */
export function ExperimentDropdown({
  reference,
  config,
  columns,
  timeColumn,
  columnOverrides,
  onChange,
  onTimeColumnChange,
  onColumnOverrideChange,
}: Props) {
  if (!reference) {
    return (
      <div className="dd-body">
        <div className="dd-header">
          <span className="dd-header__title">Эксперимент</span>
          <span className="dd-header__hint">Загрузка справочника…</span>
        </div>
      </div>
    );
  }

  const installation = reference.installations.find(
    (i) => i.key === config.installation,
  );
  const gas = reference.gases.find((g) => g.key === config.gas);
  const electrolyte = reference.electrolytes.find(
    (e) => e.key === config.electrolyte,
  );

  function handleInstallation(key: string) {
    const inst = reference!.installations.find((i) => i.key === key);
    const defaultVolume =
      inst && inst.default_volume_m3 > 0 ? inst.default_volume_m3 : null;
    onChange({
      installation: key || null,
      reactor_volume_m3: defaultVolume,
      method: activeMethodKey(inst),
    });
  }

  function handleGas(key: string) {
    const g = reference!.gases.find((x) => x.key === key);
    const fraction = g?.is_mixture ? g.default_fraction_a ?? 0.5 : null;
    onChange({
      gas: key || null,
      gas_fraction_a: fraction,
      stoichiometric_number: getDefaultStoichiometricNumber(g, fraction),
    });
  }

  function handleGasFraction(value: string) {
    const fraction = value === "" ? null : Number(value);
    onChange({
      gas_fraction_a: fraction,
      stoichiometric_number: getDefaultStoichiometricNumber(gas, fraction),
    });
  }

  function handleElectrolyte(key: string) {
    onChange({
      electrolyte: key || "none",
      electrolyte_mass_fraction:
        key && key !== "none" ? config.electrolyte_mass_fraction ?? 0.03 : null,
    });
  }

  function handleColumnOverride(role: string, value: string) {
    const next = { ...columnOverrides };
    if (value) next[role] = value;
    else delete next[role];
    onColumnOverrideChange(next);
  }

  return (
    <div className="dd-body">
      <div className="dd-header">
        <span className="dd-header__title">Эксперимент</span>
        <span className="dd-header__hint">
          Установка, газ, раствор, методика
        </span>
      </div>

      {/* ── Установка ──────────────────────────────── */}
      <div className="exp-section">
        <div className="exp-section__title">Установка</div>
        <div className="field-grid">
          <div className="field">
            <label>Тип</label>
            <select
              className="input"
              value={config.installation ?? ""}
              onChange={(e) => handleInstallation(e.target.value)}
            >
              <option value="">— выбрать —</option>
              {reference.installations.map((i) => (
                <option key={i.key} value={i.key}>
                  {i.label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Методика</label>
            <select
              className="input"
              value={config.method ?? ""}
              onChange={(e) => onChange({ method: e.target.value || null })}
              disabled={!installation}
            >
              <option value="">— выбрать —</option>
              {installation?.methods.map((m) => (
                <option
                  key={m.key}
                  value={m.key}
                  disabled={m.status !== "active"}
                >
                  {m.label}
                  {m.status !== "active" ? " · в разработке" : ""}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Объём реактора, м³</label>
            <input
              className="input"
              type="number"
              step="0.0001"
              value={config.reactor_volume_m3 ?? ""}
              placeholder={
                installation && installation.default_volume_m3 > 0
                  ? installation.default_volume_m3.toString()
                  : "укажите вручную"
              }
              onChange={(e) =>
                onChange({
                  reactor_volume_m3:
                    e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
          </div>
          <div className="field">
            <label>
              Стехиометрия <i>N</i>
            </label>
            <input
              className="input"
              type="number"
              step="0.1"
              value={config.stoichiometric_number ?? ""}
              placeholder={gas?.default_stoichiometric_number?.toString() ?? "N"}
              onChange={(e) =>
                onChange({
                  stoichiometric_number:
                    e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
          </div>
        </div>
      </div>

      {/* ── Газ ────────────────────────────────────── */}
      <div className="exp-section">
        <div className="exp-section__title">Гидратообразователь</div>
        <div className="field-grid">
          <div className="field">
            <label>Газ</label>
            <select
              className="input"
              value={config.gas ?? ""}
              onChange={(e) => handleGas(e.target.value)}
            >
              <option value="">— выбрать —</option>
              {reference.gases.map((g) => (
                <option key={g.key} value={g.key}>
                  {g.label}
                </option>
              ))}
            </select>
          </div>
          {gas?.is_mixture && (
            <div className="field">
              <label>
                Доля {gas.components[0]?.label}, x₁
              </label>
              <input
                className="input"
                type="number"
                step="0.01"
                min="0"
                max="1"
                value={config.gas_fraction_a ?? ""}
                onChange={(e) => handleGasFraction(e.target.value)}
              />
            </div>
          )}
        </div>
      </div>

      {/* ── Маппинг каналов ───────────────────────── */}
      {installation && (
        <div className="exp-section">
          <div className="exp-section__title">Каналы файла</div>
          <div className="field-grid">
            <div className="field">
              <label>Столбец времени</label>
              <select
                className="input"
                value={timeColumn ?? ""}
                onChange={(e) => onTimeColumnChange(e.target.value || null)}
                disabled={columns.length === 0}
              >
                <option value="">Время</option>
                {columns.map((column) => (
                  <option key={column} value={column}>
                    {column}
                  </option>
                ))}
              </select>
            </div>
            {installation.channels.map((channel) => (
              <div className="field" key={channel.role}>
                <label>
                  {channel.label}
                  {!channel.required ? " (необяз.)" : ""}
                </label>
                <select
                  className="input"
                  value={columnOverrides[channel.role] ?? ""}
                  onChange={(e) =>
                    handleColumnOverride(channel.role, e.target.value)
                  }
                  disabled={columns.length === 0}
                >
                  <option value="">{channel.default_column}</option>
                  {columns.map((column) => (
                    <option key={column} value={column}>
                      {column}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Раствор ────────────────────────────────── */}
      <div className="exp-section">
        <div className="exp-section__title">Раствор</div>
        <div className="field-grid">
          <div className="field">
            <label>Электролит</label>
            <select
              className="input"
              value={config.electrolyte ?? ""}
              onChange={(e) => handleElectrolyte(e.target.value)}
            >
              <option value="none">Чистая вода</option>
              {reference.electrolytes.map((e) => (
                <option key={e.key} value={e.key}>
                  {e.label} · ρ {e.density_kg_m3} кг/м³
                </option>
              ))}
            </select>
          </div>
          {electrolyte && electrolyte.key !== "none" && (
            <div className="field">
              <label>Массовая доля, w</label>
              <input
                className="input"
                type="number"
                step="0.001"
                min="0"
                max="1"
                value={config.electrolyte_mass_fraction ?? ""}
                onChange={(e) =>
                  onChange({
                    electrolyte_mass_fraction:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              />
            </div>
          )}
          <div className="field">
            <label>Промоутер</label>
            <select
              className="input"
              value={config.promoter ?? ""}
              onChange={(e) =>
                onChange({ promoter: e.target.value || null })
              }
            >
              <option value="">— нет —</option>
              {reference.promoters.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* ── Массы ──────────────────────────────────── */}
      <div className="exp-section">
        <div className="exp-section__title">Массы (§7.1–§7.2)</div>
        <div className="field-grid">
          <div className="field">
            <label>
              Масса раствора <i>m</i>ₛ, г
            </label>
            <input
              className="input"
              type="number"
              step="0.01"
              value={config.m_s_g ?? ""}
              placeholder="100"
              onChange={(e) =>
                onChange({
                  m_s_g: e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
          </div>
          <div className="field">
            <label>
              Масса газа <i>m</i>g, г
            </label>
            <input
              className="input"
              type="number"
              step="0.01"
              value={config.m_g_g ?? ""}
              placeholder="10"
              onChange={(e) =>
                onChange({
                  m_g_g: e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
          </div>
        </div>
      </div>
    </div>
  );
}

function activeMethodKey(
  installation: ReferenceResponse["installations"][number] | undefined,
): string | null {
  return installation?.methods.find((m) => m.status === "active")?.key ?? null;
}

function getDefaultStoichiometricNumber(
  gas: ReferenceResponse["gases"][number] | undefined,
  fractionA: number | null,
): number | null {
  if (!gas) return null;
  if (!gas.is_mixture) return gas.default_stoichiometric_number ?? null;

  const first = gas.components[0]?.default_stoichiometric_number;
  const second = gas.components[1]?.default_stoichiometric_number;
  if (
    first === null ||
    first === undefined ||
    second === null ||
    second === undefined
  ) {
    return gas.default_stoichiometric_number ?? null;
  }

  const x1 = fractionA ?? gas.default_fraction_a ?? 0.5;
  return x1 * first + (1 - x1) * second;
}

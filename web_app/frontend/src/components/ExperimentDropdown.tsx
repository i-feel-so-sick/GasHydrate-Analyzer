import type { ExperimentConfig, ReferenceResponse } from "../lib/types";

type Props = {
  reference: ReferenceResponse | null;
  config: ExperimentConfig;
  onChange: (patch: Partial<ExperimentConfig>) => void;
};

/** Cascading config form for ТЗ §1–§7: installation, gas, solution, masses. */
export function ExperimentDropdown({ reference, config, onChange }: Props) {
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
    onChange({
      installation: key || null,
      reactor_volume_m3:
        config.reactor_volume_m3 ?? inst?.default_volume_m3 ?? null,
      method: inst?.methods[0]?.key ?? null,
    });
  }

  function handleGas(key: string) {
    const g = reference!.gases.find((x) => x.key === key);
    onChange({
      gas: key || null,
      gas_fraction_a: g?.is_mixture ? g.default_fraction_a ?? 0.5 : null,
    });
  }

  function handleElectrolyte(key: string) {
    onChange({
      electrolyte: key || null,
      electrolyte_mass_fraction:
        key && key !== "none" ? config.electrolyte_mass_fraction ?? 0.03 : null,
    });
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
                  disabled={m.status !== "ready"}
                >
                  {m.label}
                  {m.status !== "ready" ? " · в разработке" : ""}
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
              placeholder={installation?.default_volume_m3.toString() ?? "0.001"}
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
              placeholder="6"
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
                onChange={(e) =>
                  onChange({
                    gas_fraction_a:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              />
            </div>
          )}
        </div>
      </div>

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
              <option value="">— выбрать —</option>
              {reference.electrolytes.map((e) => (
                <option key={e.key} value={e.key}>
                  {e.label}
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

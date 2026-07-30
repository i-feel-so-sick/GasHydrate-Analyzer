import type {
  ChartSpec,
  ChartVisualSettings,
  ChartVisualSettingsOverrides,
  PlotSettingsPayload,
} from "../lib/types";

const markerOptions = [
  { value: "o", label: "Круг" },
  { value: "s", label: "Квадрат" },
  { value: "^", label: "Треугольник вверх" },
  { value: "D", label: "Ромб" },
  { value: "v", label: "Треугольник вниз" },
  { value: "<", label: "Треугольник влево" },
  { value: ">", label: "Треугольник вправо" },
  { value: "p", label: "Пятиугольник" },
  { value: "h", label: "Шестиугольник" },
  { value: "*", label: "Звезда" },
];

type Props = {
  charts: ChartSpec[];
  baseSettings: PlotSettingsPayload;
  overrides: ChartVisualSettingsOverrides;
  onPatch: (chartId: string, patch: Partial<ChartVisualSettings>) => void;
  onReset: (chartId: string) => void;
  onClose: () => void;
};

export function OverlayChartSettingsPanel({
  charts,
  baseSettings,
  overrides,
  onPatch,
  onReset,
  onClose,
}: Props) {
  return (
    <div
      className="overlay-settings-popover"
      role="dialog"
      aria-label="Настройки графиков"
    >
      <div className="overlay-settings-popover__header">
        <div>
          <div className="overlay-settings-popover__title">
            Настройки графиков
          </div>
          <div className="overlay-settings-popover__hint">
            Изменения применяются сразу
          </div>
        </div>
        <button
          type="button"
          className="overlay-settings-popover__close"
          onClick={onClose}
          aria-label="Закрыть настройки графиков"
          title="Закрыть"
        >
          ×
        </button>
      </div>

      <div className="overlay-settings-popover__list">
        {charts.map((chart) => {
          const override = overrides[chart.id];
          const settings: ChartVisualSettings = {
            line_width: baseSettings.line_width,
            line_alpha: baseSettings.line_alpha,
            show_markers: baseSettings.show_markers,
            marker_size: baseSettings.marker_size,
            marker_style: baseSettings.marker_style,
            ...override,
          };

          return (
            <section className="overlay-chart-settings" key={chart.id}>
              <div className="overlay-chart-settings__heading">
                <span title={chart.title}>{chart.title}</span>
                {override && (
                  <button
                    type="button"
                    className="overlay-chart-settings__reset"
                    onClick={() => onReset(chart.id)}
                  >
                    Сбросить
                  </button>
                )}
              </div>

              <div className="overlay-chart-settings__grid">
                <label className="overlay-chart-setting">
                  <span>Толщина линии</span>
                  <div className="range-row">
                    <input
                      type="range"
                      min="0.5"
                      max="12"
                      step="0.5"
                      value={settings.line_width}
                      onChange={(event) =>
                        onPatch(chart.id, {
                          line_width: Number(event.target.value),
                        })
                      }
                    />
                    <span className="range-row__value">
                      {settings.line_width} px
                    </span>
                  </div>
                </label>

                <label className="overlay-chart-setting">
                  <span>Прозрачность</span>
                  <div className="range-row">
                    <input
                      type="range"
                      min="0.1"
                      max="1"
                      step="0.05"
                      value={settings.line_alpha}
                      onChange={(event) =>
                        onPatch(chart.id, {
                          line_alpha: Number(event.target.value),
                        })
                      }
                    />
                    <span className="range-row__value">
                      {Math.round(settings.line_alpha * 100)}%
                    </span>
                  </div>
                </label>

                <label className="toggle overlay-chart-setting__toggle">
                  <input
                    type="checkbox"
                    checked={settings.show_markers}
                    onChange={(event) =>
                      onPatch(chart.id, {
                        show_markers: event.target.checked,
                      })
                    }
                  />
                  Показывать маркеры
                </label>

                <label className="overlay-chart-setting">
                  <span>Размер маркера</span>
                  <div className="range-row">
                    <input
                      type="range"
                      min="1"
                      max="24"
                      step="1"
                      value={settings.marker_size}
                      disabled={!settings.show_markers}
                      onChange={(event) =>
                        onPatch(chart.id, {
                          marker_size: Number(event.target.value),
                        })
                      }
                    />
                    <span className="range-row__value">
                      {settings.marker_size}
                    </span>
                  </div>
                </label>

                <label className="overlay-chart-setting">
                  <span>Форма маркера</span>
                  <select
                    className="input"
                    value={settings.marker_style}
                    disabled={!settings.show_markers}
                    onChange={(event) =>
                      onPatch(chart.id, { marker_style: event.target.value })
                    }
                  >
                    {markerOptions.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}

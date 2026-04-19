import type { Markers, PickingMode } from "../lib/types";

type Props = {
  markers: Markers;
  pickingMode: PickingMode;
  onSetPickingMode: (mode: PickingMode) => void;
  onResetMarker: (kind: "ini" | "fin") => void;
  onResetAll: () => void;
  disabled?: boolean;
};

function formatTimestamp(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const ss = String(d.getSeconds()).padStart(2, "0");
  return `${hh}:${mm}:${ss}`;
}

/**
 * Strip above charts: pick start/end timestamps, see what's set, reset.
 * Active picking mode is highlighted; click on chart snaps to nearest row.
 */
export function PickingStrip({
  markers,
  pickingMode,
  onSetPickingMode,
  onResetMarker,
  onResetAll,
  disabled,
}: Props) {
  const isPickingIni = pickingMode === "ini";
  const isPickingFin = pickingMode === "fin";

  function toggle(mode: "ini" | "fin") {
    onSetPickingMode(pickingMode === mode ? null : mode);
  }

  return (
    <div className={`picking-strip${disabled ? " is-disabled" : ""}`}>
      <div className="picking-strip__group">
        <button
          type="button"
          className={`picking-chip picking-chip--ini${
            markers.ini ? " is-set" : ""
          }${isPickingIni ? " is-active" : ""}`}
          onClick={() => toggle("ini")}
          disabled={disabled}
          title="Выбрать момент начала гидратообразования (§7.4)"
        >
          <span className="picking-chip__dot" aria-hidden />
          <span className="picking-chip__label">Начало</span>
          <span className="picking-chip__value">
            {formatTimestamp(markers.ini)}
          </span>
        </button>
        {markers.ini && !disabled && (
          <button
            type="button"
            className="picking-chip__reset"
            onClick={() => onResetMarker("ini")}
            aria-label="Сбросить начало"
            title="Сбросить «Начало»"
          >
            ×
          </button>
        )}
      </div>

      <div className="picking-strip__group">
        <button
          type="button"
          className={`picking-chip picking-chip--fin${
            markers.fin ? " is-set" : ""
          }${isPickingFin ? " is-active" : ""}`}
          onClick={() => toggle("fin")}
          disabled={disabled}
          title="Выбрать момент окончания процесса (§7.6)"
        >
          <span className="picking-chip__dot" aria-hidden />
          <span className="picking-chip__label">Конец</span>
          <span className="picking-chip__value">
            {formatTimestamp(markers.fin)}
          </span>
        </button>
        {markers.fin && !disabled && (
          <button
            type="button"
            className="picking-chip__reset"
            onClick={() => onResetMarker("fin")}
            aria-label="Сбросить конец"
            title="Сбросить «Конец»"
          >
            ×
          </button>
        )}
      </div>

      <div className="picking-strip__hint">
        {pickingMode
          ? `Кликните по графику, чтобы выбрать ${
              pickingMode === "ini" ? "начало" : "конец"
            }`
          : "Выберите две точки на графиках для расчёта §7"}
      </div>

      {(markers.ini || markers.fin) && !disabled && (
        <button
          type="button"
          className="btn btn-ghost btn-primary--sm"
          onClick={onResetAll}
        >
          Сбросить всё
        </button>
      )}
    </div>
  );
}

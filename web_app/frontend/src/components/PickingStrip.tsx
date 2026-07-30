import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { Markers, PickingMode } from "../lib/types";
import {
  formatHour,
  formatTimestamp,
  markerHour,
  nearestHourIndex,
  parseHour,
  type MarkerKind,
} from "../picking";

type Props = {
  markers: Markers;
  pickingMode: PickingMode;
  timestampsIso?: string[];
  hours?: number[];
  onSetPickingMode: (mode: PickingMode) => void;
  onSetMarker: (kind: "ini" | "fin", timestampIso: string) => void;
  onResetMarker: (kind: "ini" | "fin") => void;
  onResetAll: () => void;
  disabled?: boolean;
};

/**
 * Strip above charts: pick start/end timestamps, see what's set, reset.
 * Active picking mode is highlighted; click or manual hour input snaps to nearest row.
 */
export function PickingStrip({
  markers,
  pickingMode,
  timestampsIso = [],
  hours = [],
  onSetPickingMode,
  onSetMarker,
  onResetMarker,
  onResetAll,
  disabled,
}: Props) {
  const isPickingIni = pickingMode === "ini";
  const isPickingFin = pickingMode === "fin";
  const [draftHours, setDraftHours] = useState({ ini: "", fin: "" });
  const [manualError, setManualError] = useState("");
  const skipNextBlur = useRef({ ini: false, fin: false });
  const hourRange = useMemo(() => {
    let min = Number.POSITIVE_INFINITY;
    let max = Number.NEGATIVE_INFINITY;
    for (const hour of hours) {
      if (!Number.isFinite(hour)) continue;
      min = Math.min(min, hour);
      max = Math.max(max, hour);
    }
    return Number.isFinite(min) && Number.isFinite(max) ? { min, max } : null;
  }, [hours]);

  useEffect(() => {
    setDraftHours({
      ini: formatHour(markerHour(markers.ini, timestampsIso, hours)),
      fin: formatHour(markerHour(markers.fin, timestampsIso, hours)),
    });
    setManualError("");
  }, [hours, markers.fin, markers.ini, timestampsIso]);

  function toggle(mode: "ini" | "fin") {
    onSetPickingMode(pickingMode === mode ? null : mode);
  }

  function applyManualHour(kind: MarkerKind) {
    const raw = draftHours[kind];
    if (!raw.trim()) {
      onResetMarker(kind);
      setManualError("");
      return;
    }

    const value = parseHour(raw);
    if (value === null || Number.isNaN(value)) {
      setManualError("Введите время числом в часах, например 60.7578.");
      return;
    }
    if (!hourRange || timestampsIso.length === 0) {
      setManualError("Нет временной шкалы. Сначала постройте графики установки.");
      return;
    }
    if (value < hourRange.min || value > hourRange.max) {
      setManualError(
        `Введите значение от ${formatHour(hourRange.min)} до ${formatHour(hourRange.max)} ч.`,
      );
      return;
    }

    const idx = nearestHourIndex(value, hours);
    const timestampIso = idx === null ? null : timestampsIso[idx];
    if (!timestampIso || idx === null) {
      setManualError("Не удалось сопоставить число со строкой данных.");
      return;
    }

    onSetMarker(kind, timestampIso);
    setDraftHours((cur) => ({ ...cur, [kind]: formatHour(hours[idx]) }));
    setManualError("");
  }

  function resetDraft(kind: MarkerKind) {
    setDraftHours((cur) => ({
      ...cur,
      [kind]: formatHour(markerHour(markers[kind], timestampsIso, hours)),
    }));
    setManualError("");
  }

  function handleManualKeyDown(
    kind: MarkerKind,
    event: KeyboardEvent<HTMLInputElement>,
  ) {
    if (event.key === "Enter") {
      event.preventDefault();
      skipNextBlur.current[kind] = true;
      applyManualHour(kind);
      event.currentTarget.blur();
    }
    if (event.key === "Escape") {
      event.preventDefault();
      skipNextBlur.current[kind] = true;
      resetDraft(kind);
      event.currentTarget.blur();
    }
  }

  function handleManualBlur(kind: MarkerKind) {
    if (skipNextBlur.current[kind]) {
      skipNextBlur.current[kind] = false;
      return;
    }
    applyManualHour(kind);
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

      <div className="picking-manual" aria-label="Точный ввод отрезка">
        {(["ini", "fin"] as const).map((kind) => (
          <label className="picking-manual__field" key={kind}>
            <span className="picking-manual__label">
              {kind === "ini" ? "Начало, ч" : "Конец, ч"}
            </span>
            <span className="picking-manual__input-wrap">
              <input
                className="picking-manual__input"
                value={draftHours[kind]}
                placeholder="0.0000"
                inputMode="decimal"
                disabled={disabled}
                onChange={(event) =>
                  setDraftHours((cur) => ({
                    ...cur,
                    [kind]: event.target.value,
                  }))
                }
                onBlur={() => handleManualBlur(kind)}
                onKeyDown={(event) => handleManualKeyDown(kind, event)}
              />
              <span className="picking-manual__unit">ч</span>
            </span>
          </label>
        ))}
      </div>

      <div className="picking-strip__hint">
        {pickingMode
          ? `Кликните по графику, чтобы выбрать ${
              pickingMode === "ini" ? "начало" : "конец"
            }`
          : hourRange
          ? `Выберите точки на графике или введите X от ${formatHour(
              hourRange.min,
            )} до ${formatHour(hourRange.max)} ч`
          : "Выберите две точки на графиках для расчёта §7"}
        {manualError && (
          <span className="picking-strip__manual-error">{manualError}</span>
        )}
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

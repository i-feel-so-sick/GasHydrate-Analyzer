export type MarkerKind = "ini" | "fin";

const sortedHoursCache = new WeakMap<number[], boolean>();

export function formatTimestamp(iso: string | null): string {
  if (!iso) return "—";
  const parts = iso.match(
    /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/,
  );
  if (parts) {
    const [, year, month, day, hour, minute, second = "00"] = parts;
    return `${day}.${month}.${year} ${hour}:${minute}:${second}`;
  }

  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const year = String(date.getFullYear());
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hour = String(date.getHours()).padStart(2, "0");
  const minute = String(date.getMinutes()).padStart(2, "0");
  const second = String(date.getSeconds()).padStart(2, "0");
  return `${day}.${month}.${year} ${hour}:${minute}:${second}`;
}

export function formatHour(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "";
  return value.toFixed(6).replace(/0+$/, "").replace(/\.$/, "");
}

export function parseHour(raw: string): number | null {
  const normalized = raw.trim().replace(",", ".");
  if (!normalized) return null;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : Number.NaN;
}

/** Return the nearest finite point, with a fast path for sorted datasets. */
export function nearestHourIndex(value: number, hours: number[]): number | null {
  if (!Number.isFinite(value) || hours.length === 0) return null;

  let sorted = sortedHoursCache.get(hours);
  if (sorted === undefined) {
    sorted = true;
    for (let index = 0; index < hours.length; index += 1) {
      if (
        !Number.isFinite(hours[index]) ||
        (index > 0 && hours[index] < hours[index - 1])
      ) {
        sorted = false;
        break;
      }
    }
    sortedHoursCache.set(hours, sorted);
  }

  if (!sorted) {
    let nearestIndex: number | null = null;
    let nearestDistance = Number.POSITIVE_INFINITY;
    for (let index = 0; index < hours.length; index += 1) {
      if (!Number.isFinite(hours[index])) continue;
      const distance = Math.abs(hours[index] - value);
      if (distance < nearestDistance) {
        nearestIndex = index;
        nearestDistance = distance;
      }
    }
    return nearestIndex;
  }

  let low = 0;
  let high = hours.length - 1;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (hours[middle] < value) low = middle + 1;
    else high = middle;
  }
  if (
    low > 0 &&
    Math.abs(hours[low - 1] - value) <= Math.abs(hours[low] - value)
  ) {
    low -= 1;
  }
  return low;
}

export function markerHour(
  marker: string | null,
  timestampsIso: string[],
  hours: number[],
): number | null {
  if (!marker) return null;
  const index = timestampsIso.indexOf(marker);
  if (index < 0 || index >= hours.length || !Number.isFinite(hours[index])) {
    return null;
  }
  return hours[index];
}

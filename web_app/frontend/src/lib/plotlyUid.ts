const FNV_OFFSET_BASIS_64 = 0xcbf29ce484222325n;
const FNV_PRIME_64 = 0x100000001b3n;

/**
 * Build a stable Plotly trace id which is also safe to use in CSS selectors.
 *
 * Plotly includes trace uids in generated class names and selectors, so raw
 * chart ids (which can contain colons, spaces, or non-ASCII characters) must
 * never be passed through unchanged.
 */
export function makePlotlyTraceUid(...parts: unknown[]): string {
  const serialized = stableSerialize(parts);
  const readable = parts
    .map(readablePart)
    .filter(Boolean)
    .join("-")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9_-]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "")
    .slice(0, 48);

  return `trace-${readable || "series"}-${fnv1a64(serialized)}`;
}

function readablePart(value: unknown): string {
  switch (typeof value) {
    case "string":
    case "number":
    case "bigint":
    case "boolean":
      return String(value);
    default:
      return "";
  }
}

function stableSerialize(value: unknown): string {
  const seen = new WeakMap<object, number>();
  let nextReference = 0;

  const visit = (current: unknown): string => {
    if (current === null) return "null";

    switch (typeof current) {
      case "undefined":
        return "undefined";
      case "string":
        return `string:${current.length}:${current}`;
      case "boolean":
        return `boolean:${current ? 1 : 0}`;
      case "number":
        if (Number.isNaN(current)) return "number:NaN";
        if (current === Infinity) return "number:Infinity";
        if (current === -Infinity) return "number:-Infinity";
        if (Object.is(current, -0)) return "number:-0";
        return `number:${current}`;
      case "bigint":
        return `bigint:${current}`;
      case "symbol":
        return `symbol:${Symbol.keyFor(current) ?? current.description ?? ""}`;
      case "function":
        return `function:${current.name}`;
      case "object": {
        const object = current as object;
        const reference = seen.get(object);
        if (reference !== undefined) return `reference:${reference}`;
        seen.set(object, nextReference);
        nextReference += 1;

        if (current instanceof Date) {
          const time = current.getTime();
          return `date:${Number.isNaN(time) ? "invalid" : current.toISOString()}`;
        }
        if (Array.isArray(current)) {
          return `array:[${current.map(visit).join(",")}]`;
        }

        const entries = Object.keys(current as Record<string, unknown>)
          .sort()
          .map((key) => `${visit(key)}=${visit((current as Record<string, unknown>)[key])}`);
        return `object:{${entries.join(",")}}`;
      }
    }

    return "unknown";
  };

  return visit(value);
}

function fnv1a64(value: string): string {
  let hash = FNV_OFFSET_BASIS_64;
  for (let index = 0; index < value.length; index += 1) {
    const codeUnit = value.charCodeAt(index);
    hash ^= BigInt(codeUnit & 0xff);
    hash = BigInt.asUintN(64, hash * FNV_PRIME_64);
    hash ^= BigInt(codeUnit >>> 8);
    hash = BigInt.asUintN(64, hash * FNV_PRIME_64);
  }
  return hash.toString(36).padStart(13, "0");
}

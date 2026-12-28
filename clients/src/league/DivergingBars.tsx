/** Bars either side of a zero line, one row per team: name, bar, value. The zero line stands
 * where the numbers put it, so no width is kept for a side that has little or nothing. Made
 * of ordinary HTML so a long team name wraps instead of being cut, and the values have a
 * column of their own, however large the number. */
import type { JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";

export interface BarRow {
  /** The team's number: it picks the disc's color. */
  readonly key: number;
  readonly name: string;
  readonly value: number;
  /** The value in words, with its sign. */
  readonly text: string;
}

/** Length of a value's bar as a fraction (0..1) of its side, whose longest is `biggest`. */
export function barFraction(value: number, biggest: number): number {
  if (value === 0) return 0;
  return Math.min(1, Math.abs(value) / Math.max(biggest, 1e-9));
}

/** The largest loss and the largest gain, both as positive numbers (0: none on that side).
 * The two sides share the width in this proportion, which keeps one scale for both. */
export function sidesOf(values: readonly number[]): {
  readonly loss: number;
  readonly gain: number;
} {
  return { loss: Math.max(0, ...values.map((v) => -v)), gain: Math.max(0, ...values) };
}

/** Room in ems the column of values needs: the longest text, at most 0.62 em a character,
 * plus a gap. */
export function labelReserve(texts: readonly string[]): number {
  return Math.max(3, ...texts.map((t) => t.length)) * 0.62 + 0.8;
}

/** The two columns either side of the zero line. A side in use never closes completely, so
 * its shortest bar shows; without any loss the line stands at the left. */
export function sideColumns(values: readonly number[]): string {
  const { loss, gain } = sidesOf(values);
  if (loss === 0) return "1px minmax(0, 1fr)";
  const left = loss / (loss + gain);
  return `minmax(4px, ${left.toFixed(4)}fr) minmax(4px, ${(1 - left).toFixed(4)}fr)`;
}

export function DivergingBars(props: {
  readonly rows: readonly BarRow[];
  readonly summary: string;
}): JSX.Element {
  const { rows } = props;
  const values = rows.map((r) => r.value);
  const { loss, gain } = sidesOf(values);
  const columns = sideColumns(values);
  const reserve = labelReserve(rows.map((r) => r.text));
  return (
    <ul
      class="otc-bars"
      aria-label={props.summary}
      style={{ "--otc-reserve": `${reserve.toFixed(1)}em` }}
    >
      {rows.map((row) => {
        const up = row.value >= 0;
        const length = barFraction(row.value, up ? gain : loss) * 100;
        const bar = (
          <span
            class={`otc-bar ${up ? "otc-pos" : "otc-neg"}`}
            style={{ width: `${length.toFixed(2)}%` }}
          />
        );
        return (
          <li key={row.key} class="otc-row">
            <TeamDisc team={row.key} name={row.name} size="s" />
            <span class="otc-name">{row.name}</span>
            <span class="otc-val">{row.text}</span>
            <span class="otc-track" style={{ gridTemplateColumns: columns }} aria-hidden="true">
              <span class="otc-half otc-left">{up ? null : bar}</span>
              <span class="otc-half otc-right">{up ? bar : null}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

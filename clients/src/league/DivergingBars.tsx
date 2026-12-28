/** Bars either side of a zero line, one row per team: name, bar, value. The zero line stands
 * where the numbers put it, so no width is kept for a side that has little or nothing. Made
 * of ordinary HTML so a long team name wraps instead of being cut, and the values have a
 * column of their own, however large the number. */
import type { JSX } from "preact";

import { TeamTap } from "./TeamTap";
import { CHARTKIT_CSS } from "./chartkit";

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
          <li key={row.key} class="otc-row ot-taps">
            <TeamTap team={row.key} name={row.name} size="s" />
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

export const BARS_CSS = `${CHARTKIT_CSS}
.otc-bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-row { display: grid; grid-template-columns: 28px minmax(6em, 30%) minmax(0, 1fr) var(--otc-reserve, 4em); align-items: center; gap: 10px; min-height: 40px; padding: 4px 0; box-sizing: border-box; }
.otc-name { color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.otc-track { grid-area: 1 / 3; display: grid; align-items: center; min-height: 26px; }
.otc-half { display: flex; align-items: center; min-width: 0; min-height: inherit; }
.otc-left { justify-content: flex-end; border-right: 1px solid var(--ot-axis); }
.otc-right { justify-content: flex-start; }
.otc-bar { height: 16px; min-width: 2px; flex: none; }
.otc-pos { background: var(--ot-gain); border-radius: 0 4px 4px 0; }
.otc-neg { background: var(--ot-loss); border-radius: 4px 0 0 4px; }
.otc-val { grid-area: 1 / 4; text-align: right; color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-md); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
/* A phone: the bar under the name, so it has the row's whole width. */
@media (max-width: 480px) {
  .otc-row { grid-template-columns: 28px minmax(0, 1fr) auto; gap: 2px var(--ot-space-2); min-height: 52px; }
  .otc-row > :is([data-team], .ots-team) { grid-row: 1 / 3; }
  .otc-val { grid-area: 1 / 3; }
  .otc-track { grid-area: 2 / 2 / 3 / 4; min-height: 16px; }
  .otc-bar { height: 12px; }
}
@media (forced-colors: active) { .otc-bar { forced-color-adjust: none; background: CanvasText; } }
`;

/** Bars either side of a zero line, one row per team. Made of ordinary HTML so a long
 * team name wraps instead of being cut and a value label always has room, however
 * large the number: the longest bar stops short of the edge by the label's width. */
import type { JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";
import { CHARTKIT_CSS } from "./chartkit";

export interface BarRow {
  /** The team's number: it picks the disc's color. */
  readonly key: number;
  readonly name: string;
  readonly value: number;
  /** The text at the bar's end, with its sign. */
  readonly text: string;
}

/** Fraction (0..1) of the available length for a value; a bar never vanishes. */
export function barFraction(value: number, biggest: number): number {
  if (value === 0) return 0;
  return Math.min(1, Math.abs(value) / Math.max(biggest, 1e-9));
}

/** Room in ems the value labels need at a bar's end: the longest text, at most 0.62 em a
 * character, plus a gap. */
export function labelReserve(texts: readonly string[]): number {
  return Math.max(3, ...texts.map((t) => t.length)) * 0.62 + 0.8;
}

export function DivergingBars(props: {
  readonly rows: readonly BarRow[];
  readonly summary: string;
}): JSX.Element {
  const { rows } = props;
  const reserve = labelReserve(rows.map((r) => r.text));
  const biggest = Math.max(1e-9, ...rows.map((r) => Math.abs(r.value)));
  return (
    <ul
      class="otc-bars"
      aria-label={props.summary}
      style={{ "--otc-reserve": `${reserve.toFixed(1)}em` }}
    >
      {rows.map((row) => {
        const up = row.value >= 0;
        const fraction = barFraction(row.value, biggest);
        const bar = (
          <span
            class={`otc-bar ${up ? "otc-pos" : "otc-neg"}`}
            style={{ width: `calc((100% - var(--otc-reserve, 4em)) * ${fraction.toFixed(4)})` }}
            aria-hidden="true"
          />
        );
        const value = <span class="otc-val">{row.text}</span>;
        return (
          <li key={row.key} class="otc-row">
            <TeamDisc team={row.key} name={row.name} size="s" />
            <span class="otc-name">{row.name}</span>
            <span class="otc-track">
              <span class="otc-half otc-left">
                {up ? null : value}
                {up ? null : bar}
              </span>
              <span class="otc-half otc-right">
                {up ? bar : null}
                {up ? value : null}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export const BARS_CSS = `${CHARTKIT_CSS}
.otc-bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-row { display: grid; grid-template-columns: 28px minmax(6em, 30%) 1fr; align-items: center; gap: 10px; min-height: 40px; padding: 4px 0; box-sizing: border-box; }
.otc-name { color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.otc-track { display: grid; grid-template-columns: 1fr 1fr; align-items: center; min-height: 26px; }
.otc-half { display: flex; align-items: center; gap: 6px; min-width: 0; }
.otc-left { justify-content: flex-end; border-right: 1px solid var(--ot-axis); }
.otc-right { justify-content: flex-start; }
.otc-bar { height: 16px; min-width: 2px; flex: none; }
.otc-pos { background: var(--ot-gain); border-radius: 0 4px 4px 0; }
.otc-neg { background: var(--ot-loss); border-radius: 4px 0 0 4px; }
.otc-val { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-md); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
@media (max-width: 480px) { .otc-row { grid-template-columns: 28px minmax(5em, 40%) 1fr; gap: var(--ot-space-2); } }
`;

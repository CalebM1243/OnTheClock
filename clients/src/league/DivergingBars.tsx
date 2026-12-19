/** Bars either side of a zero line, one row per team. Made of ordinary HTML so a long
 * team name wraps instead of being cut and a value label always has room, however
 * large the number: the longest bar stops short of the edge by the label's width. */
import type { JSX } from "preact";

import { CHARTKIT_CSS } from "./chartkit";

export interface BarRow {
  readonly key: string | number;
  readonly name: string;
  readonly value: number;
  /** The text at the bar's end, with its sign. */
  readonly text: string;
  /** Exact figures for the hover / tap card (the row is focusable when there are some). */
  readonly detail?: readonly { readonly label: string; readonly value: string }[];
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

/** The card a row shows when pointed at, focused or tapped: exact figures. */
export function DetailCard(props: {
  readonly title: string;
  readonly detail: readonly { readonly label: string; readonly value: string }[];
}): JSX.Element {
  return (
    <span class="otc-detail" aria-hidden="true">
      <strong>{props.title}</strong>
      {props.detail.map((d) => (
        <span key={d.label} class="otc-detail-row">
          <span>{d.label}</span>
          <b>{d.value}</b>
        </span>
      ))}
    </span>
  );
}

export function DivergingBars(props: {
  readonly rows: readonly BarRow[];
  readonly summary: string;
  /** luck: amber and blue; gain (default): green and red, always with a signed label. */
  readonly tone?: "luck" | "gain";
}): JSX.Element {
  const { rows } = props;
  const reserve = labelReserve(rows.map((r) => r.text));
  const biggest = Math.max(1e-9, ...rows.map((r) => Math.abs(r.value)));
  return (
    <ul
      class={`otc-bars${props.tone === "luck" ? " otc-luck" : ""}`}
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
          <li key={row.key} class="otc-row" tabindex={row.detail === undefined ? undefined : 0}>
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
            {row.detail === undefined ? null : <DetailCard title={row.name} detail={row.detail} />}
          </li>
        );
      })}
    </ul>
  );
}

export const BARS_CSS = `${CHARTKIT_CSS}
.otc-bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; --otc-pos: #2fb487; --otc-neg: #ee6a5c; }
.otc-bars.otc-luck { --otc-pos: #ffb224; --otc-neg: #4d8ff0; }
.otc-row { display: grid; grid-template-columns: minmax(6.5em, 30%) 1fr; align-items: center; gap: 12px; min-height: 30px; padding: 2px 6px; margin: 0 -6px; border-radius: 4px; border-top: 1px solid #1c232c; }
.otc-row:first-child { border-top: 0; }
.otc-row { position: relative; }
.otc-row:hover, .otc-row:focus-within { background: #161d26; }
.otc-row:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 1px; }
.otc-detail { display: none; position: absolute; z-index: 3; left: 50%; top: 100%; transform: translateX(-50%); min-width: 190px; max-width: 280px; padding: 9px 11px; border-radius: 6px; background: #1b222b; border: 1px solid #3a4452; box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: 12px; color: #cfd6df; flex-direction: column; gap: 3px; pointer-events: none; }
.otc-row:hover .otc-detail, .otc-row:focus .otc-detail { display: flex; }
.otc-detail strong { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #a7b1bf; margin-bottom: 2px; }
.otc-detail-row { display: flex; justify-content: space-between; gap: 16px; }
.otc-detail-row b { color: #fff; font-variant-numeric: tabular-nums; }
.otc-name { color: #cfd6df; font-size: 13.5px; line-height: 1.25; text-align: right; overflow-wrap: anywhere; }
.otc-track { display: grid; grid-template-columns: 1fr 1fr; align-items: center; min-height: 26px; }
.otc-half { display: flex; align-items: center; gap: 7px; min-width: 0; }
.otc-left { justify-content: flex-end; border-right: 1px solid #4a5361; }
.otc-right { justify-content: flex-start; }
.otc-bar { height: 14px; min-width: 2px; flex: none; }
.otc-pos { background: var(--otc-pos); border-radius: 0 3px 3px 0; }
.otc-neg { background: var(--otc-neg); border-radius: 3px 0 0 3px; }
.otc-val { color: #f4f6f9; font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
@media (max-width: 480px) { .otc-row { grid-template-columns: minmax(5.5em, 34%) 1fr; gap: 8px; } .otc-name { font-size: 13px; } }
`;

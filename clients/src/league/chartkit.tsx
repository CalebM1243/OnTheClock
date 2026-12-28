/** Shared pieces of the League page's line charts. */
import { SCRUB_CSS } from "./chart-scrub";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

/** Round axis values from `lo` to `hi` (about `count` of them, steps of 1, 2, 5 × 10ⁿ),
 * always including zero when it lies in range. */
export function niceTicks(lo: number, hi: number, count = 4): number[] {
  const span = hi - lo;
  if (!(span > 0)) return [lo];
  const raw = span / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(raw));
  const unit = raw / power;
  const step = (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
  const ticks: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step)
    ticks.push(Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(12)));
  return ticks;
}

/** A tick as text, thousands separated: whole numbers, or as many digits as steps under 1
 * need, so that two ticks never read the same. */
export function tickText(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** A chart narrower than this has room to name only a few of its lines. */
const NARROW = 480;

/** The lines a chart `width` wide names at their ends. With room, all of them. On a phone at
 * most four: yours, the one picked, the first and the last of `ranked` (best first). */
export function namedLines(
  ranked: readonly number[],
  width: number,
  mine: number | null,
  picked: number | null,
): ReadonlySet<number> {
  return width >= NARROW ? new Set(ranked) : mainLines(ranked, mine, picked);
}

/** Yours, the one picked, and the first and last of `ranked`: those that are in the league. */
export function mainLines(
  ranked: readonly number[],
  mine: number | null,
  picked: number | null,
): ReadonlySet<number> {
  const wanted = [mine, picked, ranked[0], ranked.at(-1)];
  return new Set(wanted.filter((n): n is number => typeof n === "number" && ranked.includes(n)));
}

export interface EndLabel {
  readonly team: number;
  readonly y: number;
}

/** Heights for the labels at the lines' ends: those that would touch are nudged apart, down
 * first, and back up when that passes `bottom`. */
export function spreadLabels(
  ends: readonly EndLabel[],
  gap: number,
  bottom: number,
): ReadonlyMap<number, number> {
  const rows = ends
    .map(({ team, y }) => ({ team, y }))
    .sort((a, b) => a.y - b.y || a.team - b.team);
  for (let i = 1; i < rows.length; i++) {
    const prev = rows[i - 1];
    const row = rows[i];
    if (prev && row && row.y - prev.y < gap) row.y = prev.y + gap;
  }
  for (let i = rows.length - 1; i >= 0; i--) {
    const row = rows[i];
    const below = rows[i + 1];
    if (row) row.y = Math.min(row.y, below ? below.y - gap : bottom);
  }
  return new Map(rows.map((r) => [r.team, r.y]));
}

/** Draws at the size the screen gives it, so text keeps its size on a phone instead of
 * shrinking with the picture. */
export function ChartBox(props: {
  readonly height: number;
  readonly children: (width: number) => ComponentChildren;
  readonly label: string;
}): JSX.Element {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const node = ref.current;
    if (node === null || typeof ResizeObserver === "undefined") return undefined;
    const read = (): void => {
      const next = Math.round(node.getBoundingClientRect().width);
      if (next >= 240) setWidth(next);
    };
    read();
    const watcher = new ResizeObserver(read);
    watcher.observe(node);
    return () => watcher.disconnect();
  }, []);
  return (
    <div ref={ref} class="otc-chartbox">
      <svg
        width={width}
        height={props.height}
        viewBox={`0 0 ${width} ${props.height}`}
        role="img"
        aria-label={props.label}
      >
        {props.children(width)}
      </svg>
    </div>
  );
}

export interface LegendItem {
  readonly key: string | number;
  readonly colour: string;
  readonly name: string;
  readonly value: string;
}

/** The lines named under the chart, each with where it ended. */
export function LineLegend(props: { readonly items: readonly LegendItem[] }): JSX.Element {
  return (
    <ul class="otc-legend">
      {props.items.map((item) => (
        <li key={item.key}>
          <span class="otc-swatch" style={{ background: item.colour }} aria-hidden="true" />
          <span class="otc-legend-name">{item.name}</span>
          <span class="otc-legend-val">{item.value}</span>
        </li>
      ))}
    </ul>
  );
}

export const CHARTKIT_CSS = `${SCRUB_CSS}
.otc-chartbox { width: 100%; }
.otc-chartbox svg { display: block; max-width: 100%; height: auto; }
.otc-legend { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 18px; }
.otc-legend li { display: flex; align-items: center; gap: 6px; font-size: var(--ot-text-sm); color: var(--ot-text-2); min-width: 0; }
.otc-swatch { width: 14px; height: 4px; border-radius: 2px; flex: none; }
.otc-legend-name { overflow-wrap: anywhere; }
.otc-legend-val { color: var(--ot-text); font-variant-numeric: tabular-nums; font-weight: 600; }
.otc-grid { stroke: var(--ot-line); stroke-width: 1; }
.otc-zero { stroke: var(--ot-axis); stroke-width: 1; }
@media (forced-colors: active) { .ots-frame .otc-tick { fill: CanvasText; } }
.otc-tick { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
`;

/** Shared pieces of the League page's line charts. */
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

/** A tick as text: whole numbers, thousands separated. */
export function tickText(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

export interface Readout {
  /** x of the crosshair, in the chart's own pixels. */
  readonly x: number;
  readonly title: string;
  readonly rows: readonly {
    readonly colour: string;
    readonly name: string;
    readonly value: string;
  }[];
}

function Tip(props: { readonly spot: Readout; readonly width: number }): JSX.Element {
  const { spot, width } = props;
  const flip = spot.x > width * 0.6;
  return (
    <div
      class="otc-tip"
      aria-hidden="true"
      style={{
        left: `${(spot.x / width) * 100}%`,
        transform: `translateX(${flip ? "calc(-100% - 12px)" : "12px"})`,
      }}
    >
      <strong>{spot.title}</strong>
      {spot.rows.map((row) => (
        <span key={row.name} class="otc-tip-row">
          <i style={{ background: row.colour }} />
          <span>{row.name}</span>
          <b>{row.value}</b>
        </span>
      ))}
    </div>
  );
}

/** Draws at the size the screen gives it, so text keeps its size on a phone instead of
 * shrinking with the picture. With `readout`, pointing at the chart (or touching it) draws
 * a crosshair and a small card of the values at that spot. */
export function ChartBox(props: {
  readonly height: number;
  readonly children: (width: number) => ComponentChildren;
  readonly label: string;
  readonly readout?: (x: number, width: number) => Readout | null;
  readonly top?: number;
  readonly bottom?: number;
  /** Draw at this width and scale down to fit (the chart's geometry is fixed). */
  readonly fixedWidth?: number;
}): JSX.Element {
  const ref = useRef<HTMLDivElement>(null);
  const [measured, setWidth] = useState(640);
  const width = props.fixedWidth ?? measured;
  const [spot, setSpot] = useState<Readout | null>(null);
  useEffect(() => {
    const node = ref.current;
    if (node === null || typeof ResizeObserver === "undefined" || props.fixedWidth !== undefined)
      return undefined;
    const read = (): void => {
      const next = Math.round(node.getBoundingClientRect().width);
      if (next >= 240) setWidth(next);
    };
    read();
    const watcher = new ResizeObserver(read);
    watcher.observe(node);
    return () => watcher.disconnect();
  }, []);
  const point = (event: PointerEvent): void => {
    const node = ref.current;
    if (node === null || props.readout === undefined) return;
    const box = node.getBoundingClientRect();
    const scale = box.width > 0 ? width / box.width : 1;
    setSpot(props.readout((event.clientX - box.left) * scale, width));
  };
  return (
    <div
      ref={ref}
      class="otc-chartbox"
      onPointerMove={props.readout === undefined ? undefined : point}
      onPointerDown={props.readout === undefined ? undefined : point}
      onPointerLeave={() => setSpot(null)}
    >
      <svg
        width={width}
        height={props.height}
        style={props.fixedWidth === undefined ? undefined : { width: "100%", minWidth: "600px" }}
        viewBox={`0 0 ${width} ${props.height}`}
        role="img"
        aria-label={props.label}
      >
        {props.children(width)}
        {spot === null ? null : (
          <line
            class="otc-cross"
            x1={spot.x}
            x2={spot.x}
            y1={props.top ?? 8}
            y2={props.height - (props.bottom ?? 28)}
          />
        )}
      </svg>
      {spot === null ? null : <Tip spot={spot} width={width} />}
    </div>
  );
}

/** The chart's name in small capitals, then the one-line finding it shows, then what the
 * numbers are: the page reads like a sports desk's chart, not a generic dashboard. */
export function ChartHead(props: {
  readonly id: string;
  readonly kicker: string;
  readonly headline: string;
  readonly sub?: string;
}): JSX.Element {
  return (
    <header class="otc-head">
      <h2 id={props.id} class="otc-kicker">
        {props.kicker}
      </h2>
      <p class="otc-headline">{props.headline}</p>
      {props.sub === undefined ? null : <p class="otc-sub">{props.sub}</p>}
    </header>
  );
}

/** Long explanations fold away under a plain summary line, so the numbers come first and
 * the page isn't a wall of small print. */
export function Note(props: { readonly children: ComponentChildren }): JSX.Element {
  return (
    <details class="otc-how">
      <summary>How this is figured</summary>
      <p>{props.children}</p>
    </details>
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

export const CHARTKIT_CSS = `
.otc-how { margin: 14px 0 0; font-size: 13px; color: #a7b1bf; }
.otc-how summary { cursor: pointer; display: inline-flex; align-items: center; min-height: 32px; color: #8a95a5; font-size: 12px; letter-spacing: 0.04em; }
.otc-how summary:hover { color: #cfd6df; }
.otc-how summary:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.ots-card .otc-how p { margin: 6px 0 0; line-height: 1.5; max-width: 70ch; }
.otc-head { margin: 0 0 14px; }
.ots-card h2.otc-kicker { margin: 0 0 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: #ffb224; }
.otc-headline { margin: 0; font-size: 20px; line-height: 1.25; font-weight: 700; letter-spacing: -0.01em; color: #f4f6f9; text-wrap: balance; }
.otc-sub { margin: 6px 0 0; font-size: 13px; line-height: 1.4; color: #a7b1bf; }
.otc-chartbox { position: relative; width: 100%; touch-action: pan-y; }
.otc-chartbox svg { display: block; max-width: 100%; height: auto; overflow: visible; }
.otc-cross { stroke: #cfd6df; stroke-width: 1; stroke-dasharray: 3 3; }
.otc-tip { position: absolute; top: 6px; z-index: 2; pointer-events: none; display: flex; flex-direction: column; gap: 3px; min-width: 150px; max-width: 260px; padding: 9px 11px; border-radius: 6px; background: #1b222b; border: 1px solid #3a4452; box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: 12px; color: #cfd6df; }
.otc-tip strong { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #a7b1bf; margin-bottom: 2px; }
.otc-tip-row { display: grid; grid-template-columns: 10px 1fr auto; align-items: center; gap: 7px; }
.otc-tip-row i { width: 10px; height: 3px; border-radius: 2px; }
.otc-tip-row b { color: #fff; font-variant-numeric: tabular-nums; }
.otc-legend { list-style: none; margin: 12px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 20px; }
.otc-legend li { display: flex; align-items: center; gap: 7px; font-size: 13px; color: #cfd6df; min-width: 0; }
.otc-swatch { width: 14px; height: 3px; border-radius: 2px; flex: none; }
.otc-legend-name { overflow-wrap: anywhere; }
.otc-legend-val { color: #f4f6f9; font-variant-numeric: tabular-nums; font-weight: 700; }
.otc-grid { stroke: #232b36; stroke-width: 1; }
.otc-zero { stroke: #4a5361; stroke-width: 1; }
.otc-tick { fill: #a7b1bf; font-size: 12px; font-variant-numeric: tabular-nums; }
`;

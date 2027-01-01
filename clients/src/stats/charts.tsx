/**
 * The stats page's charts: plain SVG drawn by Preact (no chart library, nothing the
 * page's strict CSP would refuse). Ours is amber, what it is compared with is neutral,
 * and our own numbers the other way round are pale amber. Each mark carries a native tooltip (`<title>`), and every chart sits next to
 * a table of the same numbers.
 *
 * A chart is drawn at the width it is shown at (one SVG unit = one CSS pixel), so text
 * keeps its size on a phone; below `STACK_BELOW` pixels the labels go above the marks
 * instead of beside them.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

export const OURS = "var(--ot-series-1)";
/** What the advice is compared with (the real manager, the baseline): neutral. */
export const OTHER = "var(--ot-text-2)";
/** Our own numbers the other way round (without pick odds, flat limits): paler amber, still
 * 3:1 on a card in light mode; its dots are hollow, so the shade alone never tells. */
export const FADED = "color-mix(in srgb, var(--ot-series-1) 82%, var(--ot-surface))";
const SURFACE = "var(--ot-surface)";
const INK = "var(--ot-text)";
const MUTED = "var(--ot-muted)";
const GRID = "var(--ot-grid)";

export const DEFAULT_WIDTH = 640;
export const STACK_BELOW = 520;
const RIGHT_PAD = 64;
const LEFT_PAD = 22;

/** Where things go in a chart of a given width. */
export interface Geometry {
  readonly width: number;
  /** Labels above the marks (narrow) rather than to their left. */
  readonly stacked: boolean;
  readonly plotLeft: number;
  readonly plotWidth: number;
  /** Extra height each row takes for its label when stacked. */
  readonly labelRow: number;
}

export function geometry(width: number): Geometry {
  const w = Math.max(240, Math.round(width));
  const stacked = w < STACK_BELOW;
  const plotLeft = stacked ? LEFT_PAD : Math.min(200, Math.round(w * 0.3));
  return {
    width: w,
    stacked,
    plotLeft,
    plotWidth: w - plotLeft - RIGHT_PAD,
    labelRow: stacked ? 16 : 0,
  };
}

/** `value` on a linear scale from `[lo, hi]` to the plot's x pixels. */
export function scaleX(g: Geometry, value: number, lo: number, hi: number): number {
  if (hi <= lo) return g.plotLeft;
  const clamped = Math.min(hi, Math.max(lo, value));
  return g.plotLeft + ((clamped - lo) / (hi - lo)) * g.plotWidth;
}

/** A tidy axis range around the values, always including zero. */
export function niceRange(values: readonly number[], step: number): [number, number] {
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  return [Math.floor(lo / step) * step, Math.ceil(hi / step) * step];
}

/** Axis ticks; on a narrow chart every other one, so their labels don't touch. */
export function ticks(g: Geometry, lo: number, hi: number, step: number): number[] {
  const out: number[] = [];
  for (let at = lo; at <= hi + 1e-9 && out.length < 50; at += step) out.push(at);
  const every = g.plotWidth / Math.max(1, out.length - 1) < 44 ? 2 : 1;
  return out.filter((_, index) => index % every === 0);
}

/** Measures its own width and draws `children(geometry)`; until it is measured (and
 * where the browser can't measure, as in tests) it draws at `DEFAULT_WIDTH`. */
export function Sized(props: {
  readonly children: (g: Geometry) => ComponentChildren;
}): JSX.Element {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(DEFAULT_WIDTH);
  useEffect(() => {
    const element = ref.current;
    if (element === null || typeof ResizeObserver === "undefined") return;
    const measure = (): void => {
      const seen = element.clientWidth;
      if (seen > 0) setWidth(seen);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return (
    <div ref={ref} class="ots-sized">
      {props.children(geometry(width))}
    </div>
  );
}

export interface TipData {
  readonly title: string;
  readonly rows: readonly {
    readonly colour: string;
    readonly name: string;
    readonly value: string;
  }[];
}

type TipHandlers = {
  onPointerMove: (event: PointerEvent) => void;
  onPointerDown: (event: PointerEvent) => void;
  onPointerLeave: () => void;
};

/** Holds a chart and, while a mark is pointed at (or touched), a small card of its
 * numbers beside the pointer. The marks get their handlers from `at(card)`. */
function TipFrame(props: {
  readonly width: number;
  readonly children: (at: (card: TipData) => TipHandlers) => ComponentChildren;
}): JSX.Element {
  const ref = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; card: TipData } | null>(null);
  const at = (card: TipData): TipHandlers => {
    const move = (event: PointerEvent): void => {
      const box = ref.current?.getBoundingClientRect();
      if (box === undefined) return;
      setTip({ x: event.clientX - box.left, y: event.clientY - box.top, card });
    };
    return { onPointerMove: move, onPointerDown: move, onPointerLeave: () => setTip(null) };
  };
  return (
    <div ref={ref} class="ots-tipframe">
      {props.children(at)}
      {tip === null ? null : (
        <div
          class="ots-tip"
          aria-hidden="true"
          style={{
            left: `${tip.x}px`,
            top: `${Math.max(0, tip.y - 12)}px`,
            transform: `translate(${tip.x > props.width * 0.55 ? "calc(-100% - 14px)" : "14px"}, -100%)`,
          }}
        >
          <strong>{tip.card.title}</strong>
          {tip.card.rows.map((row) => (
            <span key={row.name} class="ots-tip-row">
              <i style={{ background: row.colour }} />
              <span>{row.name}</span>
              <b>{row.value}</b>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function Axis(props: {
  readonly g: Geometry;
  readonly lo: number;
  readonly hi: number;
  readonly step: number;
  readonly height: number;
  readonly format: (value: number) => string;
}): JSX.Element {
  const { g, lo, hi, height, format } = props;
  return (
    <g class="ots-axis">
      {ticks(g, lo, hi, props.step).map((at) => {
        const x = scaleX(g, at, lo, hi);
        return (
          <g key={at}>
            <line x1={x} x2={x} y1={0} y2={height - 22} stroke={GRID} stroke-width={1} />
            <text x={x} y={height - 6} fill={MUTED} font-size={12} text-anchor="middle">
              {format(at)}
            </text>
          </g>
        );
      })}
    </g>
  );
}

/** A row's label: left of the plot, or above the row when stacked. */
function RowLabel(props: {
  readonly g: Geometry;
  readonly y: number;
  readonly text: string;
}): JSX.Element {
  const { g, y, text } = props;
  return g.stacked ? (
    <text x={g.plotLeft} y={y - 6} fill={INK} font-size={13}>
      {text}
    </text>
  ) : (
    <text x={g.plotLeft - 12} y={y + 4} fill={INK} font-size={13} text-anchor="end">
      {text}
    </text>
  );
}

export interface IntervalRow {
  readonly label: string;
  readonly series: "ours" | "other";
  readonly value: number;
  readonly low: number;
  readonly high: number;
  readonly tip: string;
}

const ROW_H = 34;

function IntervalMark(props: {
  readonly g: Geometry;
  readonly row: IntervalRow;
  readonly y: number;
  readonly range: readonly [number, number];
  readonly format: (value: number) => string;
  readonly handlers: (card: TipData) => TipHandlers;
}): JSX.Element {
  const { g, row, y, format } = props;
  const [lo, hi] = props.range;
  const color = row.series === "ours" ? OURS : FADED;
  const rowH = ROW_H + g.labelRow;
  return (
    <g
      class="ots-mark"
      {...props.handlers({
        title: row.label,
        rows: [
          { colour: color, name: "Edge", value: format(row.value) },
          {
            colour: color,
            name: "95% interval",
            value: `${format(row.low)} to ${format(row.high)}`,
          },
        ],
      })}
    >
      <title>{row.tip}</title>
      <rect
        class="ots-band"
        x={0}
        y={y - ROW_H / 2 - g.labelRow}
        width={g.width}
        height={rowH}
        fill="transparent"
      />
      <RowLabel g={g} y={g.stacked ? y - 6 : y} text={row.label} />
      <line
        x1={scaleX(g, row.low, lo, hi)}
        x2={scaleX(g, row.high, lo, hi)}
        y1={y}
        y2={y}
        stroke={color}
        stroke-width={2}
        stroke-linecap="round"
      />
      <circle
        cx={scaleX(g, row.value, lo, hi)}
        cy={y}
        r={row.series === "ours" ? 6 : 4.5}
        fill={row.series === "ours" ? color : SURFACE}
        stroke={row.series === "ours" ? SURFACE : color}
        stroke-width={2}
      />
      <text
        x={scaleX(g, row.high, lo, hi) + 8}
        y={y + 4}
        fill={INK}
        font-size={13}
        // The zero line or a grid line may run behind the number: it stops around it.
        stroke={SURFACE}
        stroke-width={4}
        paint-order="stroke"
      >
        {format(row.value)}
      </text>
    </g>
  );
}

/** Dots with 95% intervals against a zero line (the comparison). */
export function IntervalChart(props: {
  readonly g: Geometry;
  readonly rows: readonly IntervalRow[];
  readonly step: number;
  readonly zeroLabel: string;
  readonly format: (value: number) => string;
  readonly title: string;
}): JSX.Element {
  const { g, rows, format } = props;
  const [lo, hi] = niceRange(
    rows.flatMap((row) => [row.low, row.high]),
    props.step,
  );
  const top = 22;
  const rowH = ROW_H + g.labelRow;
  const height = top + rows.length * rowH + 26;
  const zero = scaleX(g, 0, lo, hi);
  return (
    <TipFrame width={g.width}>
      {(at) => (
        <svg
          class="ots-chart"
          width={g.width}
          height={height}
          viewBox={`0 0 ${g.width} ${height}`}
          role="img"
          aria-label={props.title}
        >
          <Axis g={g} lo={lo} hi={hi} step={props.step} height={height} format={format} />
          <line x1={zero} x2={zero} y1={0} y2={height - 22} stroke={MUTED} stroke-width={1.5} />
          <text x={zero + 6} y={13} fill={MUTED} font-size={12}>
            {props.zeroLabel}
          </text>
          {rows.map((row, index) => (
            <IntervalMark
              key={row.label}
              g={g}
              row={row}
              y={top + index * rowH + g.labelRow + ROW_H / 2}
              range={[lo, hi]}
              format={format}
              handlers={at}
            />
          ))}
        </svg>
      )}
    </TipFrame>
  );
}

export interface BarGroup {
  readonly label: string;
  readonly ours: number;
  readonly other: number;
}

const BAR_H = 10;
const GROUP_H = 2 * BAR_H + 2 + 16;

function Bar(props: {
  readonly handlers?: TipHandlers;
  readonly x0: number;
  readonly x1: number;
  readonly y: number;
  readonly color: string;
  readonly text: string;
  readonly tip: string;
}): JSX.Element {
  const width = Math.max(2, props.x1 - props.x0);
  return (
    <g class="ots-mark" {...props.handlers}>
      <title>{props.tip}</title>
      <rect x={props.x0} y={props.y} width={width} height={BAR_H} rx={2} fill={props.color} />
      <text x={props.x0 + width + 6} y={props.y + BAR_H - 2} fill={INK} font-size={12}>
        {props.text}
      </text>
    </g>
  );
}

function Marker(props: {
  readonly x: number;
  readonly height: number;
  readonly label: string;
}): JSX.Element {
  return (
    <g>
      <line
        x1={props.x}
        x2={props.x}
        y1={14}
        y2={props.height - 22}
        stroke={MUTED}
        stroke-width={1.5}
        stroke-dasharray="4 4"
      />
      <text x={props.x - 6} y={12} fill={MUTED} font-size={12} text-anchor="end">
        {props.label}
      </text>
    </g>
  );
}

/** Two bars per group (ours, then the comparison), from zero. A `marker` draws a
 * dashed line at a value, such as a time budget. */
export function PairedBars(props: {
  readonly g: Geometry;
  readonly groups: readonly BarGroup[];
  readonly names: readonly [string, string];
  readonly max: number;
  readonly step: number;
  readonly format: (value: number) => string;
  readonly title: string;
  readonly marker?: { readonly value: number; readonly label: string };
}): JSX.Element {
  const { g, groups, names, max, format, marker } = props;
  const top = marker === undefined ? 6 : 22;
  const groupH = GROUP_H + g.labelRow;
  const height = top + groups.length * groupH + 22;
  return (
    <TipFrame width={g.width}>
      {(at) => (
        <svg
          class="ots-chart"
          width={g.width}
          height={height}
          viewBox={`0 0 ${g.width} ${height}`}
          role="img"
          aria-label={props.title}
        >
          <Axis g={g} lo={0} hi={max} step={props.step} height={height} format={format} />
          {marker !== undefined && (
            <Marker x={scaleX(g, marker.value, 0, max)} height={height} label={marker.label} />
          )}
          {groups.map((group, index) => {
            const y = top + index * groupH + 6 + g.labelRow;
            const handlers = at({
              title: group.label,
              rows: [
                { colour: OURS, name: names[0], value: format(group.ours) },
                { colour: OTHER, name: names[1], value: format(group.other) },
              ],
            });
            return (
              <g key={group.label}>
                <RowLabel g={g} y={g.stacked ? y : y + BAR_H} text={group.label} />
                <Bar
                  handlers={handlers}
                  x0={g.plotLeft}
                  x1={scaleX(g, group.ours, 0, max)}
                  y={y}
                  color={OURS}
                  text={format(group.ours)}
                  tip={`${group.label}, ${names[0]}: ${format(group.ours)}`}
                />
                <Bar
                  handlers={handlers}
                  x0={g.plotLeft}
                  x1={scaleX(g, group.other, 0, max)}
                  y={y + BAR_H + 2}
                  color={OTHER}
                  text={format(group.other)}
                  tip={`${group.label}, ${names[1]}: ${format(group.other)}`}
                />
              </g>
            );
          })}
        </svg>
      )}
    </TipFrame>
  );
}

/** The two series' names, each by its color (identity is never color alone: the
 * bars are in the same order everywhere and every value is labeled). */
export function Legend(props: {
  readonly names: readonly [string, string];
  /** The second series' color: pale amber for our own numbers again (the default, as
   * `IntervalChart` draws them), `OTHER` for what the advice is compared with. */
  readonly second?: string;
}): JSX.Element {
  return (
    <div class="ots-legend">
      <span>
        <i style={`background:${OURS}`} />
        {props.names[0]}
      </span>
      <span>
        {/* Hollow like its dots, so the two shades never have to be told apart. */}
        {props.second === undefined ? (
          <i data-hollow style={`color:${FADED}`} />
        ) : (
          <i style={`background:${props.second}`} />
        )}
        {props.names[1]}
      </span>
    </div>
  );
}

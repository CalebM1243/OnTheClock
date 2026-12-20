/**
 * The stats page's charts: plain SVG drawn by Preact (no chart library, nothing the
 * page's strict CSP would refuse). Two series colors only, checked for color-blind
 * separation and contrast on the page's dark surface: ours (amber) and the comparison
 * (blue). Each mark carries a native tooltip (`<title>`), and every chart sits next to
 * a table of the same numbers.
 *
 * A chart is drawn at the width it is shown at (one SVG unit = one CSS pixel), so text
 * keeps its size on a phone; below `STACK_BELOW` pixels the labels go above the marks
 * instead of beside them.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { CHART, COLOR } from "../site/tokens";

export const OURS = CHART.series[0];
export const OTHER = CHART.series[1];
const SURFACE = COLOR.surface;
const INK = COLOR.text;
const MUTED = COLOR.muted;
const GRID = CHART.grid;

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
  const plotLeft = stacked ? LEFT_PAD : Math.min(190, Math.round(w * 0.3));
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
      {rows.map((row, index) => {
        const y = top + index * rowH + g.labelRow + ROW_H / 2;
        const color = row.series === "ours" ? OURS : OTHER;
        return (
          <g key={row.label} class="ots-mark">
            <title>{row.tip}</title>
            <rect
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
              r={6}
              fill={color}
              stroke={SURFACE}
              stroke-width={2}
            />
            <text x={scaleX(g, row.high, lo, hi) + 8} y={y + 4} fill={INK} font-size={13}>
              {format(row.value)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export interface BarGroup {
  readonly label: string;
  readonly ours: number;
  readonly other: number;
}

const BAR_H = 12;
const GROUP_H = 2 * BAR_H + 2 + 16;

function Bar(props: {
  readonly x0: number;
  readonly x1: number;
  readonly y: number;
  readonly color: string;
  readonly text: string;
  readonly tip: string;
}): JSX.Element {
  const width = Math.max(2, props.x1 - props.x0);
  return (
    <g class="ots-mark">
      <title>{props.tip}</title>
      <rect x={props.x0} y={props.y} width={width} height={BAR_H} rx={3} fill={props.color} />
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
        return (
          <g key={group.label}>
            <RowLabel g={g} y={g.stacked ? y : y + BAR_H} text={group.label} />
            <Bar
              x0={g.plotLeft}
              x1={scaleX(g, group.ours, 0, max)}
              y={y}
              color={OURS}
              text={format(group.ours)}
              tip={`${group.label}, ${names[0]}: ${format(group.ours)}`}
            />
            <Bar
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
  );
}

/** The two series' names, each by its color (identity is never color alone: the
 * bars are in the same order everywhere and every value is labeled). */
export function Legend(props: { readonly names: readonly [string, string] }): JSX.Element {
  return (
    <div class="ots-legend">
      <span>
        <i style={`background:${OURS}`} />
        {props.names[0]}
      </span>
      <span>
        <i style={`background:${OTHER}`} />
        {props.names[1]}
      </span>
    </div>
  );
}

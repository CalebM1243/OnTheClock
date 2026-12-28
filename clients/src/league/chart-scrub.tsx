/**
 * Reading a chart by touch: a finger dragged across it (or a mouse over it, or the arrow
 * keys) picks a week, the chart draws a line there with a dot on each team's line, and a
 * small card says the numbers of that week. Letting go puts the chart back. Up and down
 * still scrolls the page, and the League page's sideways drag leaves the chart alone.
 */
import type { ComponentChildren, JSX } from "preact";
import { useRef, useState } from "preact/hooks";

/** The room a chart leaves beside its lines, in pixels. */
export interface Sides {
  readonly left: number;
  readonly right: number;
}

/** x of the i-th of n weeks in a chart `width` wide. One week sits in the middle. */
export function weekX(index: number, count: number, width: number, sides: Sides): number {
  const span = width - sides.left - sides.right;
  return count <= 1 ? sides.left + span / 2 : sides.left + (span * index) / (count - 1);
}

/** The week nearest to `x` (from the chart's left edge) of `count` weeks drawn `width` wide. */
export function weekAt(x: number, count: number, width: number, sides: Sides): number {
  if (count <= 1) return 0;
  const span = width - sides.left - sides.right;
  const at = Math.round(((x - sides.left) / span) * (count - 1));
  return Math.min(count - 1, Math.max(0, at));
}

/** Where an arrow key takes the mark from `at` (null: nothing marked yet, start at the newest). */
export function keyWeek(key: string, at: number | null, count: number): number | null {
  if (count === 0) return null;
  const from = at ?? count - 1;
  if (key === "ArrowLeft") return at === null ? from : Math.max(0, from - 1);
  if (key === "ArrowRight") return at === null ? from : Math.min(count - 1, from + 1);
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

/** One line of the card: a team and its number at the marked week. */
export interface ScrubRow {
  readonly team: number;
  readonly name: string;
  readonly value: string;
  /** "mine" and "picked" take the page's two strong colors; the rest are plain. */
  readonly kind: "mine" | "picked" | "best" | "other";
}

/** The card's words in one sentence, for a screen reader. */
export function scrubSpoken(title: string, rows: readonly ScrubRow[]): string {
  return `${title}: ${rows.map((row) => `${row.name} ${row.value}`).join(", ")}.`;
}

export interface Scrub {
  /** The marked week's place in the list of weeks, or null. */
  readonly at: number | null;
  /** The chart's width when the week was marked. */
  readonly width: number;
}

const NONE: Scrub = { at: null, width: 0 };

/** The marked week, and the box that listens for the finger, the mouse and the keys. */
export function useScrub(count: number, sides: Sides) {
  const box = useRef<HTMLDivElement>(null);
  const [scrub, setScrub] = useState<Scrub>(NONE);
  const widthNow = (): number =>
    box.current?.querySelector("svg")?.getBoundingClientRect().width ?? 0;
  const mark = (at: number | null): void => {
    if (at === null) {
      setScrub(NONE);
      return;
    }
    if (at !== scrub.at && navigator.maxTouchPoints > 0) navigator.vibrate?.(4);
    setScrub({ at, width: widthNow() });
  };
  const onPointer = (event: PointerEvent): void => {
    const rect = box.current?.querySelector("svg")?.getBoundingClientRect();
    if (rect === undefined || rect.width === 0) return;
    mark(weekAt(event.clientX - rect.left, count, rect.width, sides));
  };
  const clear = (): void => {
    mark(null);
  };
  const onKey = (event: KeyboardEvent): void => {
    if (event.key === "Escape") {
      clear();
      return;
    }
    const next = keyWeek(event.key, scrub.at, count);
    if (next === null) return;
    event.preventDefault();
    mark(next);
  };
  const listeners = {
    onPointerDown: onPointer,
    onPointerMove: onPointer,
    onPointerUp: (event: PointerEvent) => {
      if (event.pointerType !== "mouse") clear();
    },
    onPointerLeave: clear,
    onPointerCancel: clear,
    onKeyDown: onKey,
    onBlur: clear,
  };
  return { box, scrub, listeners };
}

/** A dot on one team's line at the marked week. */
export interface ScrubDot {
  readonly team: number;
  readonly y: number;
  readonly kind: "mine" | "picked" | "other";
  /** The line's own color, where the chart colors its lines itself. */
  readonly colour?: string;
}

/** In the picture: the line at the marked week and a dot where each team's line crosses it. */
export function ScrubLine(props: {
  readonly x: number;
  readonly top: number;
  readonly bottom: number;
  readonly dots: readonly ScrubDot[];
}): JSX.Element {
  const { x } = props;
  return (
    <g class="otl-scrub-marks" aria-hidden="true">
      <line x1={x} x2={x} y1={props.top} y2={props.bottom} />
      {props.dots.map((dot) => (
        <circle
          key={dot.team}
          data-kind={dot.kind}
          cx={x}
          cy={dot.y}
          r={dot.kind === "other" && dot.colour === undefined ? 3 : 6}
          style={dot.colour === undefined ? undefined : { fill: dot.colour }}
        />
      ))}
    </g>
  );
}

/** The card beside the line, on the side with more room. */
function ScrubCard(props: {
  readonly title: string;
  readonly rows: readonly ScrubRow[];
  readonly x: number;
  readonly width: number;
}): JSX.Element {
  const { x, width } = props;
  const place = x < width / 2 ? { left: `${x + 12}px` } : { right: `${width - x + 12}px` };
  return (
    <div class="otl-scrub-card" style={place} aria-hidden="true">
      <b>{props.title}</b>
      {props.rows.map((row) => (
        <span key={row.team} data-kind={row.kind}>
          <i>{row.name}</i>
          <em>{row.value}</em>
        </span>
      ))}
    </div>
  );
}

/** A chart with its listening box around it. `children` draws the chart for the marked
 * week; `title` and `rows` say what the card holds for it. */
export function ScrubFrame(props: {
  readonly count: number;
  readonly sides: Sides;
  readonly title: (at: number) => string;
  readonly rows: (at: number) => readonly ScrubRow[];
  readonly children: (at: number | null) => ComponentChildren;
}): JSX.Element {
  const { count, sides } = props;
  const { box, scrub, listeners } = useScrub(count, sides);
  const { at } = scrub;
  const rows = at === null ? [] : props.rows(at);
  const title = at === null ? "" : props.title(at);
  return (
    <div
      ref={box}
      class="otl-scrub"
      tabindex={0}
      role="group"
      aria-label="Chart. Drag across it, or use the left and right arrow keys, to read a week."
      data-noswipe=""
      {...listeners}
    >
      {props.children(at)}
      {at !== null && (
        <ScrubCard
          title={title}
          rows={rows}
          x={weekX(at, count, scrub.width, sides)}
          width={scrub.width}
        />
      )}
      <p class="ot-sr" role="status">
        {at === null ? "" : scrubSpoken(title, rows)}
      </p>
    </div>
  );
}

export const SCRUB_CSS = `
.otl-scrub { position: relative; touch-action: pan-y; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; cursor: crosshair; border-radius: var(--ot-radius-md); }
.otl-scrub:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-scrub-marks line { stroke: var(--ot-text-2); stroke-width: 1; stroke-dasharray: 3 3; }
.otl-scrub-marks circle { fill: var(--ot-text-2); stroke: var(--ot-surface); stroke-width: 1.5; }
.otl-scrub-marks circle[data-kind="mine"] { fill: var(--ot-series-1); stroke-width: 2.5; }
.otl-scrub-marks circle[data-kind="picked"] { fill: var(--ot-series-2); stroke-width: 2.5; }
.otl-scrub-card { position: absolute; top: 0; z-index: 1; display: grid; gap: 2px; min-width: 132px; max-width: 60%; padding: var(--ot-space-2) var(--ot-space-3); box-sizing: border-box; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-raised); box-shadow: 0 8px 24px rgb(0 0 0 / 0.3); font-size: var(--ot-text-sm); color: var(--ot-text-2); pointer-events: none; }
.otl-scrub-card b { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-scrub-card span { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
.otl-scrub-card i { font-style: normal; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otl-scrub-card em { white-space: nowrap; font-style: normal; font-weight: 700; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otl-scrub-card span[data-kind="mine"] i { color: var(--ot-accent-mark); font-weight: 700; }
.otl-scrub-card span[data-kind="picked"] i { color: var(--ot-link); font-weight: 650; }
@supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
  .otl-scrub-card { background: color-mix(in srgb, var(--ot-raised) 78%, transparent); -webkit-backdrop-filter: blur(14px) saturate(1.5); backdrop-filter: blur(14px) saturate(1.5); }
}
@media (prefers-reduced-transparency: reduce), (forced-colors: active) { .otl-scrub-card { background: var(--ot-raised); -webkit-backdrop-filter: none; backdrop-filter: none; } }
@media (forced-colors: active) { .otl-scrub-marks line { stroke: CanvasText; } .otl-scrub-marks circle { fill: CanvasText; } }
@media print { .otl-scrub-card, .otl-scrub-marks { display: none; } }
`;

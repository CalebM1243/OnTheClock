/** The drawing: axes, the line, a shape for each position, faces, names, and the card of the
 * dot that is pointed at, tapped or reached with the arrow keys. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { ChartBox, niceTicks, tickText } from "../league/chartkit";
import { Tap, TapName } from "../player/Tap";
import { headUrl } from "../ui/PlayerPic";
import {
  amount,
  at,
  farthest,
  measureOf,
  placeNames,
  scaleOf,
  shortName,
  usualWords,
  type Dot,
  type Line,
} from "./chart-math";

export interface PlotProps {
  readonly dots: readonly Dot[];
  readonly line: Line | null;
  readonly x: string;
  readonly y: string;
  /** "Name in this list": whose dot is ringed. */
  readonly find: string;
  readonly faces: ReadonlySet<string>;
  readonly before: ReadonlyMap<string, { readonly x: number; readonly y: number }>;
}

const NARROW = 480;
const LEFT = 40;
const TOP = 18;
const BOTTOM = 36;
const RIGHT = 10;

const tall = (width: number): number => (width < NARROW ? width : Math.round(width * 0.58));

/** A position's shape, so that color is never the only sign. */
export function Mark(props: {
  readonly position: string;
  readonly x: number;
  readonly y: number;
  readonly r?: number;
}): JSX.Element {
  const { x, y, r = 5 } = props;
  const kind = `otpc-dot otpc-${props.position.toLowerCase()}`;
  if (props.position === "RB")
    return <rect class={kind} x={x - r} y={y - r} width={2 * r} height={2 * r} />;
  const corner = (dx: number, dy: number): string => `${x + dx * r},${y + dy * r}`;
  if (props.position === "WR")
    return (
      <polygon
        class={kind}
        points={[corner(0, -1.3), corner(1.2, 0.9), corner(-1.2, 0.9)].join(" ")}
      />
    );
  if (props.position === "TE")
    return (
      <polygon
        class={kind}
        points={[corner(0, -1.3), corner(1.3, 0), corner(0, 1.3), corner(-1.3, 0)].join(" ")}
      />
    );
  return <circle class={kind} cx={x} cy={y} r={r} />;
}

const plain = (words: string): string => words.toLowerCase().replace(/[^a-z0-9]/g, "");

/** Where the values stand on a chart `width` wide. */
function frame(props: PlotProps, width: number) {
  const before = [...props.before.values()];
  const across = scaleOf([...props.dots.map((d) => d.x), ...before.map((d) => d.x)]);
  const up = scaleOf([...props.dots.map((d) => d.y), ...before.map((d) => d.y)]);
  const height = tall(width);
  return {
    across,
    up,
    height,
    px: (value: number): number => at(across, value, LEFT, width - RIGHT),
    py: (value: number): number => at(up, value, height - BOTTOM, TOP),
  };
}

type Frame = ReturnType<typeof frame>;

function Axes(props: {
  readonly f: Frame;
  readonly width: number;
  readonly x: string;
  readonly y: string;
}): JSX.Element {
  const { f, width } = props;
  const floor = f.height - BOTTOM;
  return (
    <g class="otpc-axes">
      {niceTicks(f.up.lo, f.up.hi, 5).map((v) => (
        <g key={v}>
          <line x1={LEFT} x2={width - RIGHT} y1={f.py(v)} y2={f.py(v)} />
          <text x={LEFT - 4} y={f.py(v) + 4} text-anchor="end">
            {tickText(v)}
          </text>
        </g>
      ))}
      {niceTicks(f.across.lo, f.across.hi, width < NARROW ? 4 : 8).map((v) => (
        <text key={v} x={f.px(v)} y={floor + 14} text-anchor="middle">
          {tickText(v)}
        </text>
      ))}
      <text x={width - RIGHT} y={f.height - 4} text-anchor="end">
        {measureOf(props.x).said} →
      </text>
      <text x={2} y={TOP - 6}>
        ↑ {measureOf(props.y).said}
      </text>
    </g>
  );
}

/** The usual amount, and what each side of it means. */
function Usual(
  props: PlotProps & { readonly f: Frame; readonly width: number },
): JSX.Element | null {
  const { f, line, width } = props;
  if (line === null) return null;
  const on = (v: number): number => f.py(line.a + line.b * v);
  const noun = measureOf(props.y).noun;
  return (
    <g>
      <line
        class="otpc-line"
        x1={f.px(f.across.lo)}
        x2={f.px(f.across.hi)}
        y1={on(f.across.lo)}
        y2={on(f.across.hi)}
      />
      <text class="otpc-corner" x={LEFT + 4} y={TOP + 14}>
        More {noun} than usual
      </text>
      <text class="otpc-corner" x={width - RIGHT - 4} y={f.height - BOTTOM - 6} text-anchor="end">
        Fewer
      </text>
    </g>
  );
}

function Names(props: PlotProps & { readonly f: Frame; readonly width: number }): JSX.Element {
  const { f, width } = props;
  const named = farthest(props.dots, props.line, width < NARROW ? 5 : 12).map((d) => ({
    x: f.px(d.x),
    y: f.py(d.y),
    words: shortName(d.row.name),
  }));
  const inside = { x: LEFT, y: TOP, w: width - LEFT - RIGHT, h: f.height - TOP - BOTTOM };
  // The two corners' words keep their room.
  const corners = [
    { x: LEFT, y: TOP, w: 200, h: 20 },
    { x: width - RIGHT - 48, y: f.height - BOTTOM - 20, w: 48, h: 20 },
  ];
  // No name lies on a dot, or so near another's that it reads as his.
  const dots = props.dots.map((d) => ({ x: f.px(d.x) - 8, y: f.py(d.y) - 5, w: 16, h: 10 }));
  const taken = [...corners, ...dots];
  return (
    <g class="otpc-names">
      {placeNames(named, inside, (words) => words.length * 6.6, taken).map((name) => (
        <text key={`${name.words} ${name.x}`} x={name.x} y={name.y + 11}>
          {name.words}
        </text>
      ))}
    </g>
  );
}

function Dots(
  props: PlotProps & {
    readonly f: Frame;
    readonly picked: Dot | undefined;
    readonly onPick: (dot: Dot) => void;
  },
): JSX.Element {
  const { f, find, picked } = props;
  const wanted = plain(find);
  return (
    <g>
      {props.dots.map((d) => {
        const x = f.px(d.x);
        const y = f.py(d.y);
        const was = props.before.get(d.row.playerId);
        const face = props.faces.has(d.row.playerId) ? headUrl(d.row.playerId, "sleeper", "s") : "";
        const found = wanted !== "" && plain(d.row.name).includes(wanted);
        return (
          <g
            key={d.row.playerId}
            onPointerEnter={() => props.onPick(d)}
            onClick={() => props.onPick(d)}
          >
            {was !== undefined && (
              <line class="otpc-was" x1={f.px(was.x)} y1={f.py(was.y)} x2={x} y2={y} />
            )}
            {(found || picked === d) && <circle class="otpc-ring" cx={x} cy={y} r={13} />}
            <circle class="otpc-hit" cx={x} cy={y} r={12} />
            {face === "" ? (
              <Mark position={d.row.position} x={x} y={y} />
            ) : (
              <>
                <image
                  class="otpc-face"
                  href={face}
                  x={x - 11}
                  y={y - 11}
                  width={22}
                  height={22}
                  preserveAspectRatio="xMidYMid slice"
                />
                <Mark position={d.row.position} x={x + 8} y={y + 8} r={4} />
              </>
            )}
          </g>
        );
      })}
    </g>
  );
}

/** Everyone on the picked dot's spot. */
function Card(props: {
  readonly here: readonly Dot[];
  readonly line: Line | null;
  readonly x: string;
  readonly y: string;
}): JSX.Element {
  return (
    <div class="otpc-card" aria-live="polite">
      {props.here.length === 0 && (
        <p class="otpc-note">Tap a dot, or press the arrow keys on the chart.</p>
      )}
      {props.here.map((dot) => (
        <div key={dot.row.playerId} class="otpc-who ot-taps">
          <Tap player={{ ...dot.row }} />
          <span class="otpc-words">
            <TapName player={{ ...dot.row }} beside />
            <span class="otpc-note">
              {dot.row.team ?? ""} {dot.row.position}
            </span>
            <span>
              {measureOf(props.x).said} {amount(dot.x)}, {measureOf(props.y).said.toLowerCase()}{" "}
              {amount(dot.y)}
            </span>
            <span class="otpc-note">{usualWords(dot, props.line, props.y)}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

const STEPS: Readonly<Record<string, number>> = {
  ArrowRight: 1,
  ArrowUp: 1,
  ArrowLeft: -1,
  ArrowDown: -1,
};

export function Plot(props: PlotProps): JSX.Element {
  const [id, setId] = useState<string | null>(null);
  const index = props.dots.findIndex((d) => d.row.playerId === id);
  const picked = props.dots[index];
  const pick = (dot: Dot): void => setId(dot.row.playerId);
  const here =
    picked === undefined ? [] : props.dots.filter((d) => d.x === picked.x && d.y === picked.y);
  const onKeyDown = (e: KeyboardEvent): void => {
    const step = STEPS[e.key];
    if (step === undefined) return;
    e.preventDefault();
    const next = index < 0 ? 0 : Math.min(props.dots.length - 1, Math.max(0, index + step));
    const dot = props.dots[next];
    if (dot !== undefined) pick(dot);
  };
  const label =
    `${measureOf(props.y).said} by ${measureOf(props.x).said.toLowerCase()}, ` +
    `${props.dots.length} players. The furthest from the line are listed below.`;
  return (
    <>
      <div
        class="otpc-plot"
        tabIndex={0}
        role="group"
        aria-label="Chart. The arrow keys go from dot to dot."
        onKeyDown={onKeyDown}
      >
        <ChartBox height={tall} label={label}>
          {(width) => {
            const f = frame(props, width);
            return (
              <>
                <Axes f={f} width={width} x={props.x} y={props.y} />
                <Usual {...props} f={f} width={width} />
                <Dots {...props} f={f} picked={picked} onPick={pick} />
                <Names {...props} f={f} width={width} />
              </>
            );
          }}
        </ChartBox>
      </div>
      <Card here={here} line={props.line} x={props.x} y={props.y} />
    </>
  );
}

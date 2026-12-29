/** The picture of the Player stats chart (issue #3110): its title, season and scoring, the
 * dots with their shapes, the line and the furthest from it named. */
import {
  amount,
  at,
  farthest,
  measureOf,
  placeNames,
  scaleOf,
  shortName,
  type Dot,
  type Line,
} from "../playerstats/chart-math";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export interface StatsChartData {
  readonly dots: readonly Dot[];
  readonly line: Line | null;
  readonly x: string;
  readonly y: string;
  /** "2025 · PPR · a game" */
  readonly about: string;
}

const LEFT = MARGIN + 40;
const RIGHT = WIDTH - MARGIN;
const TOP = 330;
const BOTTOM = 1100;

function shape(x: Ctx, position: string, cx: number, cy: number, r = 9): void {
  x.fillStyle = position === "WR" || position === "TE" ? COLOR.text : COLOR.muted;
  x.beginPath();
  if (position === "RB") x.rect(cx - r, cy - r, 2 * r, 2 * r);
  else if (position === "WR") {
    x.moveTo(cx, cy - 1.3 * r);
    x.lineTo(cx + 1.2 * r, cy + 0.9 * r);
    x.lineTo(cx - 1.2 * r, cy + 0.9 * r);
  } else if (position === "TE") {
    x.moveTo(cx, cy - 1.3 * r);
    x.lineTo(cx + 1.3 * r, cy);
    x.lineTo(cx, cy + 1.3 * r);
    x.lineTo(cx - 1.3 * r, cy);
  } else x.arc(cx, cy, r, 0, 2 * Math.PI);
  x.fill();
}

export function drawStatsChart(x: Ctx, data: StatsChartData): void {
  background(x, COLOR.surface);
  put(
    x,
    `${measureOf(data.y).said} by ${measureOf(data.x).said.toLowerCase()}`,
    48,
    MARGIN,
    160,
    COLOR.text,
  );
  put(x, data.about, 36, MARGIN, 220, COLOR.muted);
  const across = scaleOf(data.dots.map((d) => d.x));
  const up = scaleOf(data.dots.map((d) => d.y));
  const px = (v: number): number => at(across, v, LEFT, RIGHT);
  const py = (v: number): number => at(up, v, BOTTOM, TOP);
  put(x, amount(Math.round(up.hi)), 26, MARGIN - 30, TOP, COLOR.muted);
  put(x, amount(Math.round(up.lo)), 26, MARGIN - 30, BOTTOM, COLOR.muted);
  put(x, amount(Math.round(across.lo)), 26, LEFT, BOTTOM + 40, COLOR.muted);
  put(x, amount(Math.round(across.hi)), 26, RIGHT - 50, BOTTOM + 40, COLOR.muted);
  if (data.line !== null) {
    const { a, b } = data.line;
    x.strokeStyle = COLOR.muted;
    x.lineWidth = 3;
    x.beginPath();
    x.moveTo(px(across.lo), py(a + b * across.lo));
    x.lineTo(px(across.hi), py(a + b * across.hi));
    x.stroke();
  }
  for (const d of data.dots) shape(x, d.row.position, px(d.x), py(d.y));
  const named = farthest(data.dots, data.line, 12).map((d) => ({
    x: px(d.x),
    y: py(d.y),
    words: shortName(cleanName(d.row.name)),
  }));
  const inside = { x: LEFT, y: TOP, w: RIGHT - LEFT, h: BOTTOM - TOP };
  for (const name of placeNames(named, inside, (words) => words.length * 13, [], 28))
    put(x, name.words, 26, name.x, name.y + 22, COLOR.text);
  put(x, "Circle QB, square RB, triangle WR, diamond TE", 26, MARGIN, BOTTOM + 90, COLOR.muted);
  foot(x);
}

export function statsChartCard(data: StatsChartData): Card {
  return {
    alt: `${APP_NAME} chart. ${measureOf(data.y).said} by ${measureOf(data.x).said.toLowerCase()}. ${data.about}.`,
    fileName: "handcuff-player-chart.png",
    draw: (x) => drawStatsChart(x, data),
  };
}

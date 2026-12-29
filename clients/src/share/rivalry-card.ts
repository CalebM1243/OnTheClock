/** The rivalry card (issue #1179): the person's record against one leaguemate, the two
 * posts of the mark as the chart. All wording is here; the teasing is about scores only. */
import { teamLabel, type TeamNames } from "../league/names";
import { extremes, rivals, type VersusRow } from "../league/rivalry";
import {
  APP_NAME,
  background,
  box,
  cleanName,
  COLOR,
  fit,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  twoLines,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export const LEAGUEMATE = "A leaguemate";

/** The favorite victim, else the nemesis, else the most games. */
export function startOpponent(rows: readonly VersusRow[]): number | null {
  const { victim, nemesis } = extremes(rows);
  return (victim ?? nemesis ?? rivals(rows)[0])?.opponent ?? null;
}

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

function teaser(row: VersusRow, seasons: number): string {
  const { wins, losses, streak } = row;
  if (streak >= 3) return `${streak} in a row and counting.`;
  if (streak <= -3) return `${-streak} losses in a row. My nemesis.`;
  if (wins === losses) return "Dead even. Someone has to settle it.";
  if (Math.max(wins, losses) >= 2 * Math.min(wins, losses)) return "This one isn't close.";
  return `Regular season games over ${count(seasons, "season", "seasons")}.`;
}

export interface RivalryData {
  readonly headline: readonly [string, string];
  readonly note: string;
  readonly wins: number;
  readonly losses: number;
  readonly mine: string;
  readonly theirs: string;
}

export interface RivalryInput {
  readonly row: VersusRow;
  readonly team: number;
  readonly names: TeamNames;
  readonly seasons: number;
  readonly leaveOut: boolean;
}

export function rivalryData(input: RivalryInput): RivalryData {
  const { row, team, names, seasons, leaveOut } = input;
  const named = (id: number): string => cleanName(teamLabel(names, id)) || `Team ${id}`;
  const tied = row.ties > 0 ? ` And ${count(row.ties, "tie", "ties")}.` : "";
  return {
    headline: [count(row.wins, "win", "wins"), `in ${count(row.games, "game", "games")}`],
    note: `${teaser(row, seasons)}${tied}`,
    wins: row.wins,
    losses: row.losses,
    mine: named(team),
    theirs: leaveOut ? LEAGUEMATE : named(row.opponent),
  };
}

const BASE = 990;
const POST = 210;

function posts(x: Ctx, data: RivalryData): void {
  const most = Math.max(data.wins, data.losses, 1);
  const sides = [
    [MARGIN, data.wins, COLOR.amber],
    [WIDTH - MARGIN - POST, data.losses, COLOR.rival],
  ] as const;
  for (const [left, n, color] of sides) {
    const height = 330 + 190 * (n / most);
    box(x, [left, BASE - height, POST, height], POST / 2, color);
    put(x, String(n), 150, left + POST / 2, BASE - height + 156, COLOR.ink, { align: "center" });
  }
}

function ball(x: Ctx): void {
  const y = BASE - 130;
  const mid = WIDTH / 2;
  const left = MARGIN + POST - 60;
  const right = WIDTH - MARGIN - POST + 60;
  const shape = (grow: number, deep: number, color: string): void => {
    x.fillStyle = color;
    x.beginPath();
    x.moveTo(left - grow, y);
    x.quadraticCurveTo(mid, y - deep, right + grow, y);
    x.quadraticCurveTo(mid, y + deep, left - grow, y);
    x.fill();
  };
  shape(30, 215, COLOR.surface);
  shape(0, 180, COLOR.amber);
  x.strokeStyle = COLOR.surface;
  x.lineWidth = 13;
  x.lineCap = "round";
  x.beginPath();
  x.moveTo(mid - 62, y);
  x.lineTo(mid + 62, y);
  for (const k of [-34, 0, 34]) {
    x.moveTo(mid + k, y - 24);
    x.lineTo(mid + k, y + 24);
  }
  x.stroke();
}

const HALF = (WIDTH - 2 * MARGIN - 40) / 2;

/** A team's name under its post, both of its lines at one size. Returns the line count. */
function drawName(x: Ctx, name: string, at: number, align: "left" | "right"): number {
  const parts = twoLines(x, name, 44, HALF);
  const shown = parts.map((part) => fit(x, part, 64, 44, HALF));
  const px = Math.min(...shown.map(([, size]) => size));
  shown.forEach(([text], i) => put(x, text, px, at, BASE + 78 + 54 * i, COLOR.text, { align }));
  return parts.length;
}

export function drawRivalry(x: Ctx, data: RivalryData): void {
  background(x, COLOR.surface);
  // Lit only when the record is something to brag about.
  if (data.wins > data.losses) light(x, { strength: 0.34 });
  put(x, "Rivalry", 56, MARGIN, 142, COLOR.amber);
  const wide = { max: 150, min: 90, width: WIDTH - 2 * MARGIN };
  data.headline.forEach((line, i) => fitted(x, line, MARGIN, 280 + 138 * i, COLOR.text, wide));
  posts(x, data);
  ball(x);
  const lines = Math.max(
    drawName(x, data.mine, MARGIN, "left"),
    drawName(x, data.theirs, WIDTH - MARGIN, "right"),
  );
  // Centered, so it reads as a line about the rivalry and not about the left team.
  fitted(x, data.note, WIDTH / 2, BASE + 142 + 52 * (lines - 1), COLOR.muted, {
    align: "center",
    max: 44,
    min: 34,
    width: WIDTH - 2 * MARGIN,
    weight: 600,
  });
  foot(x);
}

export function rivalryCard(input: RivalryInput): Card {
  const data = rivalryData(input);
  return {
    alt: `${APP_NAME} rivalry card. ${data.mine} against ${data.theirs}: ${data.headline.join(" ")}. ${data.note}`,
    fileName: "handcuff-rivalry.png",
    kind: "rivalry",
    draw: (x) => drawRivalry(x, data),
  };
}

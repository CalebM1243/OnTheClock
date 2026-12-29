/**
 * The finished draft board as one picture (issue #2072): draft spots across, rounds down,
 * each box a player in his position's color. Columns are numbers: no manager's, team's or
 * league's name is drawn, and no player photo or club logo.
 */
import { POSITION } from "../site/tokens";
import { shortName } from "../ui/DraftBoard";
import type { BoardData, BoardPick } from "./board-data";
import { APP_NAME, background, box, COLOR, fitted, foot, put, type Card, type Ctx } from "./canvas";

export const CELL_W = 200;
export const CELL_H = 108;
const GAP = 4;
const SIDE = 40;
const GUTTER = 70;
const HEAD = 190;
const FOOT = 180;

export function boardSize(data: BoardData): readonly [number, number] {
  return [2 * SIDE + GUTTER + data.teams * CELL_W, HEAD + rowsOf(data) * CELL_H + FOOT];
}

/** The rows: the draft's rounds, or in an auction the most players any team bought. */
function rowsOf(data: BoardData): number {
  if (!data.auction) return Math.max(data.rounds, ...data.picks.map((p) => p.round));
  const counts = new Map<number, number>();
  for (const p of data.picks) counts.set(p.column, (counts.get(p.column) ?? 0) + 1);
  return Math.max(1, ...counts.values());
}

/** Each box of the board: what stands in (row, column), both from 1. In an auction a
 * column is a team's players, the dearest first. A traded pick can put two in one box. */
export function boxes(data: BoardData): ReadonlyMap<string, readonly BoardPick[]> {
  const out = new Map<string, BoardPick[]>();
  const bought = new Map<number, number>();
  const picks = data.auction
    ? [...data.picks].sort((a, b) => (b.price ?? 0) - (a.price ?? 0))
    : data.picks;
  for (const pick of picks) {
    const nth = (bought.get(pick.column) ?? 0) + 1;
    bought.set(pick.column, nth);
    const key = `${data.auction ? nth : pick.round}:${pick.column}`;
    out.set(key, [...(out.get(key) ?? []), pick]);
  }
  return out;
}

/** Whether a round runs right to left, read off its picks: in a round that goes forward a
 * pick's place in the round is the draft spot it was given to. */
export function backwards(data: BoardData, round: number): boolean {
  return data.picks.some((p) => {
    const inRound = Number(p.at.split(".")[1]);
    return p.round === round && (p.from ?? p.column) !== inRound;
  });
}

const hue = (position: string | null): string =>
  (POSITION as Readonly<Record<string, string>>)[(position ?? "").toLowerCase()] ?? COLOR.line;

/** What the last line of a box says beside the usual. */
const extra = (p: BoardPick): string =>
  [p.kept ? "Kept" : "", p.from === null ? "" : `from ${p.from}`].filter(Boolean).join(" · ");

type Rect = readonly [number, number, number, number];

/** One player's box; `small` when two share a place. */
function player(x: Ctx, p: BoardPick, [left, top, width, height]: Rect, small: boolean): void {
  box(x, [left, top, width, height], 8, COLOR.surface);
  x.globalAlpha = 0.34;
  box(x, [left, top, width, height], 8, hue(p.position));
  x.globalAlpha = 1;
  const room = width - 16;
  const scale = small ? 0.62 : 1;
  const line = (n: number): number => top + Math.round(n * scale);
  fitted(x, shortName(p.name, p.position), left + 8, line(36), COLOR.text, {
    max: Math.round(34 * scale) + (small ? 4 : 0),
    min: 16,
    width: room,
  });
  const club = p.club === null ? "" : ` · ${p.club}`;
  const more = extra(p);
  // A shared box has two lines only: what is extra stands beside the position.
  const beside = small && more !== "" ? ` · ${more}` : "";
  const size = small ? 19 : 26;
  put(x, `${p.position ?? "?"}${club}${beside}`, size, left + 8, line(66), hue(p.position));
  put(x, p.at, small ? 18 : 24, left + width - 8, line(66), COLOR.soft, {
    align: "right",
    weight: 600,
  });
  if (!small && more !== "") put(x, more, 24, left + 8, line(94), COLOR.gold, { weight: 600 });
}

function cell(x: Ctx, picks: readonly BoardPick[], left: number, top: number): void {
  const width = CELL_W - GAP;
  const height = (CELL_H - GAP) / Math.max(1, picks.length);
  picks.forEach((p, i) =>
    player(
      x,
      p,
      [left, top + i * height, width, height - (picks.length > 1 ? 2 : 0)],
      picks.length > 1,
    ),
  );
}

/** A round's number and the way its picks went. */
function gutter(x: Ctx, round: number, top: number, back: boolean): void {
  const middle = SIDE + GUTTER / 2 - 4;
  put(x, String(round), 34, middle, top + 46, COLOR.soft, { align: "center" });
  const [tail, head] = back ? [middle + 18, middle - 18] : [middle - 18, middle + 18];
  const y = top + 70;
  const barb = back ? head + 9 : head - 9;
  x.strokeStyle = COLOR.muted;
  x.lineWidth = 3;
  x.beginPath();
  x.moveTo(tail, y);
  x.lineTo(head, y);
  x.moveTo(barb, y - 8);
  x.lineTo(head, y);
  x.lineTo(barb, y + 8);
  x.stroke();
}

function title(x: Ctx, data: BoardData, width: number): void {
  put(x, "Draft board", 76, SIDE, 92, COLOR.text);
  const rounds = data.auction ? "auction" : `${rowsOf(data)} rounds`;
  put(x, `${data.teams} teams · ${rounds}`, 34, width - SIDE, 92, COLOR.muted, {
    align: "right",
    weight: 600,
  });
  for (let c = 1; c <= data.teams; c++) {
    const middle = SIDE + GUTTER + (c - 0.5) * CELL_W;
    put(x, String(c), 40, middle, HEAD - 20, COLOR.gold, { align: "center" });
  }
}

function draw(x: Ctx, data: BoardData, marked: boolean): void {
  const [width, height] = boardSize(data);
  background(x, COLOR.bg, [width, height]);
  title(x, data, width);
  const found = boxes(data);
  const rows = rowsOf(data);
  for (let r = 1; r <= rows; r++) {
    const top = HEAD + (r - 1) * CELL_H;
    if (!data.auction) gutter(x, r, top, backwards(data, r));
    for (let c = 1; c <= data.teams; c++) {
      const left = SIDE + GUTTER + (c - 1) * CELL_W;
      box(x, [left, top, CELL_W - GAP, CELL_H - GAP], 8, COLOR.raised);
      cell(x, found.get(`${r}:${c}`) ?? [], left, top);
    }
  }
  if (marked && data.mine !== null) {
    const left = SIDE + GUTTER + (data.mine - 1) * CELL_W - GAP;
    x.strokeStyle = COLOR.amber;
    x.lineWidth = 6;
    x.beginPath();
    x.roundRect(left, HEAD - GAP, CELL_W + GAP, rows * CELL_H + GAP, 12);
    x.stroke();
  }
  foot(x, false, [width, height]);
}

export function boardCard(data: BoardData, marked: boolean): Card {
  return {
    // Says nothing of which column is whose: that is the switch's to tell.
    alt: `The whole draft board from ${APP_NAME}: ${data.teams} teams, ${data.picks.length} picks.`,
    fileName: "draft-board.png",
    size: boardSize(data),
    draw: (x) => draw(x, data, marked),
  };
}

/** The lineup card (issue #2009): my starters as one picture for a group chat. A rival may
 * see it, so it holds no other team, no league name, no advice and no chance to win; only
 * names and letters, never a logo or a player's photo. */
import type { LineupOut, LineupPlayerOut, LineupSeatOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { shownPoints } from "../league/counted";
import { notRated, onHisBye, ratedSeats, satOut, seatStage } from "../league/seat-game";
import { shortSlot } from "../league/slot-name";
import {
  APP_NAME,
  background,
  box,
  cleanName,
  COLOR,
  fit,
  fitted,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

/** One spot of the lineup. */
export interface LineupRow {
  readonly slot: string;
  /** Null: nobody is in the spot. */
  readonly name: string | null;
  readonly position: string | null;
  readonly team: string | null;
  /** Null: there is no number for him, or nobody is there. */
  readonly points: string | null;
  /** What the number is: "expected", "so far" or "scored". */
  readonly word: string;
}

export interface LineupData {
  readonly week: string;
  readonly team: string;
  readonly heading: string;
  readonly rows: readonly LineupRow[];
  readonly total: { readonly label: string; readonly points: string };
}

/** The seats as set. The answer leaves `setSeats` out when they are the best lineup's men,
 * and then a defender seat nobody can be named for is left out, as on the page. */
function seatsOf(lineup: LineupOut): readonly LineupSeatOut[] {
  if (lineup.setSeats !== undefined) return lineup.setSeats;
  return lineup.best.filter(
    (seat) => seat.player?.unrated === true || ratedSeats([seat]).length > 0,
  );
}

/** His number and what it is: real points once his game is on, expected before it. */
function figure(player: LineupPlayerOut): Pick<LineupRow, "points" | "word"> {
  if (notRated(player)) return { points: null, word: "not rated" };
  const points = (player.scored ?? shownPoints(player)).toFixed(1);
  if (satOut(player)) return { points, word: "didn't play" };
  if (onHisBye(player)) return { points, word: "bye" };
  if (typeof player.scored !== "number") return { points, word: "expected" };
  return { points, word: seatStage(player) === "done" ? "scored" : "so far" };
}

function row({ slot, player }: LineupSeatOut): LineupRow {
  const spot = shortSlot(slot);
  if (player === null)
    return { slot: spot, name: null, position: null, team: null, points: null, word: "" };
  return {
    slot: spot,
    name: cleanName(player.name),
    position: player.position,
    team: player.team,
    ...figure(player),
  };
}

/** Before the first kickoff, what the lineup is expected to score; after it, only real
 * points are added up, so the two are never mixed into one figure. */
function total(players: readonly LineupPlayerOut[]): LineupData["total"] {
  const sum = (of: (player: LineupPlayerOut) => number): string =>
    players.reduce((all, player) => all + of(player), 0).toFixed(1);
  if (players.every((player) => seatStage(player) === "before")) {
    return { label: "Expected total", points: sum(shownPoints) };
  }
  const over = players.every((player) => seatStage(player) === "done" || onHisBye(player));
  return {
    label: over ? "Total scored" : "Scored so far",
    points: sum((player) => player.scored ?? 0),
  };
}

export function lineupData(lineup: LineupOut): LineupData {
  const seats = seatsOf(lineup);
  return {
    week: `Week ${lineup.week}`,
    team: cleanName(lineup.team) || "My team",
    // In best ball nobody starts anyone, and a set lineup the site didn't send isn't known.
    heading: lineup.bestBall === true || !lineup.startersKnown ? "Best lineup" : "Starting lineup",
    rows: seats.map(row),
    total: total(seats.flatMap(({ player }) => (player === null ? [] : [player]))),
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const TOP = 350;
const TALL = 735;
/** More than this many spots go in two columns. */
const ONE_COLUMN = 12;
const GUTTER = 40;
const HALF = (WIDE - GUTTER) / 2;

/** A name at the biggest size that fits; one still too long keeps its first initial only. */
function nameOn(
  x: Ctx,
  player: LineupRow,
  max: number,
  min: number,
  width: number,
): readonly [string, number] {
  const name = player.name ?? "Empty";
  const whole = fit(x, name, max, min, width);
  if (whole[0] === name) return whole;
  return fit(x, shortName(name, player.position), max, min, width);
}

/** His position, unless the spot is named for it, and his team. */
const posTeam = (player: LineupRow): string[] =>
  [player.position === player.slot ? null : player.position, player.team].flatMap((part) =>
    part === null ? [] : [part],
  );

const nameColor = (player: LineupRow): string => (player.name === null ? COLOR.muted : COLOR.text);

/** A spot on one line: spot, name, position and team, number, and what the number is. */
function wideRow(x: Ctx, player: LineupRow, base: number): void {
  const soft = { max: 30, min: 22, weight: 600 } as const;
  fitted(x, player.slot, MARGIN, base, COLOR.gold, { ...soft, width: 110 });
  const [name, px] = nameOn(x, player, 46, 32, 370);
  put(x, name, px, MARGIN + 126, base, nameColor(player));
  const meta = posTeam(player).join(" · ");
  fitted(x, meta, MARGIN + 510, base, COLOR.muted, { ...soft, width: 130 });
  if (player.points !== null)
    put(x, player.points, 46, MARGIN + 776, base, COLOR.text, { align: "right" });
  fitted(x, player.word, MARGIN + 794, base, COLOR.muted, { ...soft, width: WIDE - 794 });
}

/** A spot in half the width: the name and number, and under them the rest. */
function halfRow(x: Ctx, player: LineupRow, left: number, base: number, size: number): void {
  const [name, px] = nameOn(x, player, size, size - 10, HALF - 110);
  put(x, name, px, left, base, nameColor(player));
  const right = left + HALF;
  if (player.points !== null)
    put(x, player.points, size, right, base, COLOR.text, { align: "right" });
  const under = base + size * 0.75;
  const meta = [player.slot, ...posTeam(player)].join(" · ");
  const soft = { max: 26, min: 20, weight: 600 } as const;
  fitted(x, meta, left, under, COLOR.muted, { ...soft, width: HALF - 140 });
  fitted(x, player.word, right, under, COLOR.muted, { ...soft, width: 125, align: "right" });
}

function spots(x: Ctx, rows: readonly LineupRow[]): void {
  if (rows.length <= ONE_COLUMN) {
    const each = Math.min(80, TALL / Math.max(1, rows.length));
    rows.forEach((player, i) => wideRow(x, player, TOP + each * (i + 0.72)));
    return;
  }
  const down = Math.ceil(rows.length / 2);
  const each = Math.min(120, TALL / down);
  const size = Math.min(42, Math.round(each * 0.46));
  rows.forEach((player, i) => {
    const left = MARGIN + (i < down ? 0 : HALF + GUTTER);
    halfRow(x, player, left, TOP + each * (i % down) + size, size);
  });
}

export function drawLineup(x: Ctx, data: LineupData): void {
  background(x, COLOR.surface);
  put(x, data.week, 64, MARGIN, 150, COLOR.gold);
  fitted(x, data.team, MARGIN, 252, COLOR.text, { max: 100, min: 56, width: WIDE });
  put(x, data.heading, 40, MARGIN, 312, COLOR.muted, { weight: 600 });
  spots(x, data.rows);
  box(x, [MARGIN, 1096, WIDE, 3], 1, COLOR.line);
  put(x, data.total.label, 48, MARGIN, 1166, COLOR.soft);
  put(x, data.total.points, 76, WIDTH - MARGIN, 1170, COLOR.text, { align: "right" });
  foot(x);
}

const said = (player: LineupRow): string => {
  if (player.name === null) return `${player.slot} Empty.`;
  const number = [player.points, player.word].filter(Boolean).join(" ");
  const who = [player.name, player.position, player.team].filter(Boolean).join(", ");
  return `${player.slot} ${who}, ${number}.`;
};

export function lineupCard(data: LineupData): Card {
  const spoken = data.rows.map(said).join(" ");
  return {
    alt:
      `${APP_NAME} lineup card. ${data.week}. ${data.team}. ${data.heading}. ${spoken} ` +
      `${data.total.label} ${data.total.points}.`,
    fileName: "handcuff-lineup.png",
    draw: (x) => drawLineup(x, data),
  };
}

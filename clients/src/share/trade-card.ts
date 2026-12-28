/** The trade card (issue #2046): "Would you make this trade?" and what each side gets, as
 * one picture for a league mate or a group chat. No team, manager or league name. A rival
 * may see it, so unless the person asks for our numbers both sides look the same: nothing
 * hints at which is better. Only names and letters, never a logo or a player's photo. */
import type { TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { signed } from "../league/trade-load";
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

export const QUESTION = "Would you make this trade?";
export const OUR_VIEW = "What Handcuff says";

export interface TradeColumn {
  readonly heading: string;
  readonly players: readonly Pick<TradePlayerOut, "name" | "position" | "team">[];
  /** Our number for the side, as the page words it; null: the picture doesn't show it. */
  readonly change: string | null;
}

export interface TradeData {
  readonly columns: readonly TradeColumn[];
}

/** Whether the trade has a number for each side: not one with a player we can't rate. */
export function judged(analysis: TradeAnalysisOut): boolean {
  return analysis.sides.every((side) => side.gets.every((p) => p.unrated !== true));
}

/** `you` is the person's team when it is in the trade: its side stands first, as "I get".
 * The players keep the answer's order, which says nothing about their worth. */
export function tradeData(
  analysis: TradeAnalysisOut,
  you: string | null,
  ourView: boolean,
): TradeData {
  const weeks = Math.max(analysis.weeksCounted, 1);
  const show = ourView && judged(analysis);
  const mine = analysis.sides.find((side) => side.teamId === you);
  const sides =
    mine === undefined ? analysis.sides : [mine, ...analysis.sides.filter((s) => s !== mine)];
  const heading = (side: TradeSideOut, i: number): string =>
    mine === undefined ? `Side ${"AB"[i] ?? ""}` : side === mine ? "I get" : "They get";
  return {
    columns: sides.map((side, i) => ({
      heading: heading(side, i),
      players: side.gets.map(({ name, position, team }) => ({
        name: cleanName(name),
        position,
        team,
      })),
      change: show ? `${signed(side.value / weeks)} a week` : null,
    })),
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const GUTTER = 48;
const HALF = (WIDE - GUTTER) / 2;
const TOP = 440;

/** More players a side than this are drawn smaller. */
const FULL_SIZE = 6;
/** More than this many a side don't all fit: the last row says how many are left. */
const MOST = 8;

const FULL = { name: 48, least: 34, meta: 32, each: 102 } as const;
const SMALL = { name: 40, least: 28, meta: 28, each: 78 } as const;

/** The players drawn and how many are left off. */
export function shown<T>(players: readonly T[]): readonly [readonly T[], number] {
  if (players.length <= MOST) return [players, 0];
  return [players.slice(0, MOST - 1), players.length - (MOST - 1)];
}

/** A name whole when it fits, else with its first initial only. */
function nameOn(x: Ctx, player: TradeColumn["players"][number], size: typeof FULL | typeof SMALL) {
  const whole = fit(x, player.name, size.name, size.least, HALF);
  if (whole[0] === player.name) return whole;
  return fit(x, shortName(player.name, player.position), size.name, size.least, HALF);
}

function column(x: Ctx, side: TradeColumn, left: number, size: typeof FULL | typeof SMALL): void {
  put(x, side.heading, 56, left, 370, COLOR.gold);
  box(x, [left, 390, HALF, 3], 1, COLOR.line);
  const [players, more] = shown(side.players);
  players.forEach((player, i) => {
    const base = TOP + 20 + size.each * i;
    const [name, px] = nameOn(x, player, size);
    put(x, name, px, left, base, COLOR.text);
    const meta = [player.position, player.team].filter(Boolean).join(" · ");
    const under = base + size.meta + 4;
    put(x, meta, size.meta, left, under, COLOR.muted, { weight: 600 });
  });
  if (more > 0) {
    put(x, `and ${more} more`, size.name, left, TOP + 20 + size.each * players.length, COLOR.soft);
  }
  if (side.change !== null) {
    fitted(x, side.change, left, 1172, COLOR.text, { max: 68, min: 40, width: HALF });
  }
}

export function drawTrade(x: Ctx, data: TradeData): void {
  background(x, COLOR.surface);
  fitted(x, "Would you make", MARGIN, 150, COLOR.text, { max: 108, min: 60, width: WIDE });
  fitted(x, "this trade?", MARGIN, 260, COLOR.text, { max: 108, min: 60, width: WIDE });
  const most = Math.max(...data.columns.map((side) => side.players.length));
  const size = most > FULL_SIZE ? SMALL : FULL;
  data.columns.forEach((side, i) => column(x, side, MARGIN + i * (HALF + GUTTER), size));
  if (data.columns.some((side) => side.change !== null)) {
    box(x, [MARGIN, 1064, WIDE, 3], 1, COLOR.line);
    put(x, OUR_VIEW, 36, MARGIN, 1108, COLOR.muted, { weight: 600 });
  }
  foot(x);
}

function said(side: TradeColumn): string {
  const players = side.players.map((p) => [p.name, p.position, p.team].filter(Boolean).join(", "));
  const change = side.change === null ? "" : ` ${OUR_VIEW}: ${side.change}.`;
  return `${side.heading}: ${players.join("; ") || "nothing"}.${change}`;
}

export function tradeCard(data: TradeData): Card {
  return {
    alt: `${APP_NAME} trade card. ${QUESTION} ${data.columns.map(said).join(" ")}`,
    fileName: "handcuff-trade.png",
    draw: (x) => drawTrade(x, data),
  };
}

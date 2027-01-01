/** With and without as a picture for a group chat: a player, a teammate and both averages.
 * Only names and letters, never a logo or a photo. */
import type { SplitSide } from "../core/api.gen";
import {
  APP_NAME,
  background,
  box,
  cleanName,
  COLOR,
  fitted,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "../share/canvas";

export interface SplitData {
  readonly player: string;
  readonly teammate: string;
  readonly withHim: SplitSide;
  readonly withoutHim: SplitSide;
}

const WIDE = WIDTH - 2 * MARGIN;

const line = (side: SplitSide): string =>
  `${side.points} points a game, ${side.games} game${side.games === 1 ? "" : "s"}`;

function half(x: Ctx, heading: string, side: SplitSide, top: number, most: number): void {
  fitted(x, heading, MARGIN, top, COLOR.gold, { max: 56, min: 34, width: WIDE });
  const width = most <= 0 ? 0 : Math.max((WIDE * side.points) / most, 0);
  box(x, [MARGIN, top + 36, WIDE, 40], 8, COLOR.line);
  if (width > 0) box(x, [MARGIN, top + 36, width, 40], 8, COLOR.gold);
  fitted(x, line(side), MARGIN, top + 160, COLOR.text, { max: 72, min: 40, width: WIDE });
}

export function drawSplit(x: Ctx, data: SplitData): void {
  const most = Math.max(data.withHim.points, data.withoutHim.points);
  background(x, COLOR.surface);
  fitted(x, data.player, MARGIN, 210, COLOR.text, { max: 130, min: 60, width: WIDE });
  put(x, "Fantasy points, this season", 40, MARGIN, 290, COLOR.muted, { weight: 600 });
  half(x, `With ${data.teammate}`, data.withHim, 470, most);
  half(x, `Without ${data.teammate}`, data.withoutHim, 830, most);
  foot(x);
}

export function splitCard(data: SplitData): Card {
  const clean = { ...data, player: cleanName(data.player), teammate: cleanName(data.teammate) };
  return {
    alt: `${APP_NAME} card. ${clean.player} with ${clean.teammate}: ${line(data.withHim)}. Without: ${line(data.withoutHim)}.`,
    fileName: "handcuff-with-without.png",
    draw: (x) => drawSplit(x, clean),
  };
}

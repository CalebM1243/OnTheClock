/** A past year drafted and played (#3108), drawn: the players, where each finished, and how
 * the team did. The other teams are the computer's, so nobody else is on it. */
import type { PastYearSeason } from "../core/api.gen";
import { finished, points, record } from "../past-year/words";
import { place } from "../rewind/load";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fitted,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export interface PastYearCard {
  readonly season: PastYearSeason;
  readonly teams: number;
  readonly seat: number;
}

const WIDE = WIDTH - 2 * MARGIN;
const FIRST_ROW = 440;
const ROW = 58;

const came = ({ season, teams }: PastYearCard): string =>
  season.place === 1 ? "I won the title" : `${place(season.place)} of ${teams}`;

function line({ season, seat }: PastYearCard): string {
  const mine = season.weeks.at(-1)?.table.find((row) => row.seat === seat);
  return mine === undefined ? "" : `${record(mine)}, ${points(mine.points)} points`;
}

function draw(x: Ctx, data: PastYearCard): void {
  const { season } = data;
  background(x);
  put(x, `I drafted ${season.year}`, 56, MARGIN, 142, COLOR.amber);
  fitted(x, came(data), MARGIN, 270, COLOR.text, { max: 130, min: 70, width: WIDE });
  fitted(x, line(data), MARGIN, 344, COLOR.muted, { max: 48, min: 30, width: WIDE, weight: 600 });
  season.team.forEach((pick, i) => {
    const base = FIRST_ROW + i * ROW;
    put(x, String(pick.round), 34, MARGIN, base, COLOR.amber);
    fitted(x, cleanName(pick.name), MARGIN + 64, base, COLOR.text, {
      max: 46,
      min: 30,
      width: WIDE - 330,
    });
    put(x, finished(pick), 40, WIDTH - MARGIN, base, COLOR.muted, { align: "right", weight: 600 });
  });
  foot(x);
}

export function pastYearCard(data: PastYearCard): Card {
  const { season } = data;
  const team = season.team.map((p) => `${cleanName(p.name)} ${finished(p)}`).join(", ");
  return {
    alt: `${APP_NAME} card. I drafted ${season.year}. ${came(data)}, ${line(data)}. ${team}.`,
    fileName: "handcuff-past-year.png",
    draw: (x) => draw(x, data),
  };
}

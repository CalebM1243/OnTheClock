/** The career card (#2224): the big numbers and the titles. League names only when ticked. */
import type { CareerLeague, CareerTotals } from "../core/api.gen";
import { percent, record, winShare } from "../career/words";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export interface CareerData {
  readonly record: string;
  readonly line: string;
  readonly titles: readonly { readonly season: string; readonly name: string }[];
  /** Titles beyond the ones listed. */
  readonly more: number;
}

const MOST = 6;

export function careerData(
  totals: CareerTotals,
  leagues: readonly CareerLeague[],
  names: boolean,
): CareerData {
  const won = leagues.filter((l) => l.title && (l.kind === "counted" || l.kind === "apart"));
  return {
    record: record(totals),
    line: `${percent(winShare(totals))} won, ${totals.seasons.length} seasons, ${totals.leagues} leagues`,
    titles: won.slice(0, MOST).map((l) => ({
      season: l.season,
      name: names ? cleanName(l.name) : "",
    })),
    more: Math.max(0, won.length - MOST),
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const MIDDLE = WIDTH / 2;

export function drawCareer(x: Ctx, data: CareerData): void {
  background(x, COLOR.surface);
  if (data.titles.length > 0) light(x, { strength: 0.4, rays: true });
  put(x, "My career", 64, MARGIN, 192, COLOR.text);
  const center = { align: "center" as const };
  fitted(x, data.record, MIDDLE, 400, COLOR.gold, { max: 200, min: 90, width: WIDE, ...center });
  put(x, data.line, 46, MIDDLE, 480, COLOR.muted, { ...center, weight: 600 });
  const count = data.titles.length + data.more;
  put(x, count === 1 ? "1 title" : `${count} titles`, 72, MIDDLE, 610, COLOR.text, center);
  data.titles.forEach((title, i) => {
    const text = title.name === "" ? title.season : `${title.season}  ${title.name}`;
    fitted(x, text, MIDDLE, 700 + 75 * i, COLOR.soft, { max: 58, min: 32, width: WIDE, ...center });
  });
  if (data.more > 0) {
    put(x, `and ${data.more} more`, 40, MIDDLE, 1160, COLOR.muted, { ...center, weight: 600 });
  }
  foot(x);
}

export function careerCard(data: CareerData): Card {
  return {
    alt: `${APP_NAME} career card. ${data.record}. ${data.line}.`,
    fileName: "handcuff-career.png",
    draw: (x) => drawCareer(x, data),
  };
}

/** The career card (#2224): the big numbers and the titles. League names only when ticked.
 * ESPN seasons (#2537) stay apart from Sleeper's, on a line of their own. */
import { espnSpan, espnTitles, espnTotals } from "../career/espn";
import type { CareerLeague, CareerTotals, EspnCareerLeague } from "../core/api.gen";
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
  readonly heading: string;
  readonly record: string;
  readonly line: string;
  /** The ESPN record, when Sleeper's is the big one above it. */
  readonly espn: string | null;
  /** Null: no Sleeper career, so titles aren't known. */
  readonly titles: readonly { readonly season: string; readonly name: string }[] | null;
  /** Titles beyond the ones listed. */
  readonly more: number;
}

const MOST = 6;

export function careerData(
  totals: CareerTotals | null,
  leagues: readonly CareerLeague[],
  names: boolean,
  espn: readonly EspnCareerLeague[] = [],
): CareerData {
  const on = espn.length > 0 ? espnTotals(espn) : null;
  const onEspn = espnTitles(espn).map((t) => ({
    season: t.season,
    name: names ? `${cleanName(t.league)} (ESPN)` : "ESPN",
  }));
  if (totals === null) {
    const only = on ?? espnTotals([]);
    return {
      heading: "My career on ESPN",
      record: record(only),
      line: espnSpan(only),
      espn: "Against managers still in my leagues",
      // With no title known, nothing is said of titles.
      titles: onEspn.length > 0 ? onEspn.slice(0, MOST) : null,
      more: Math.max(0, onEspn.length - MOST),
    };
  }
  const won = leagues
    .filter((l) => l.title && (l.kind === "counted" || l.kind === "apart"))
    .map((l) => ({ season: l.season, name: names ? cleanName(l.name) : "" }))
    .concat(onEspn);
  return {
    heading: on === null ? "My career" : "ESPN and Sleeper",
    record: record(totals),
    line: `${percent(winShare(totals))} won, ${totals.seasons.length} seasons, ${totals.leagues} leagues`,
    espn: on === null ? null : `ESPN, against managers still in: ${record(on)}`,
    titles: won.slice(0, MOST),
    more: Math.max(0, won.length - MOST),
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const MIDDLE = WIDTH / 2;

function drawTitles(x: Ctx, titles: NonNullable<CareerData["titles"]>, more: number): void {
  const center = { align: "center" as const };
  const count = titles.length + more;
  put(x, count === 1 ? "1 title" : `${count} titles`, 72, MIDDLE, 640, COLOR.text, center);
  titles.forEach((title, i) => {
    const text = title.name === "" ? title.season : `${title.season}  ${title.name}`;
    fitted(x, text, MIDDLE, 725 + 72 * i, COLOR.soft, { max: 58, min: 32, width: WIDE, ...center });
  });
  if (more > 0) {
    put(x, `and ${more} more`, 40, MIDDLE, 1165, COLOR.muted, { ...center, weight: 600 });
  }
}

export function drawCareer(x: Ctx, data: CareerData): void {
  background(x, COLOR.surface);
  const titles = data.titles ?? [];
  if (titles.length > 0) light(x, { strength: 0.4, rays: true });
  put(x, data.heading, 64, MARGIN, 192, COLOR.text);
  const center = { align: "center" as const };
  fitted(x, data.record, MIDDLE, 400, COLOR.gold, { max: 200, min: 90, width: WIDE, ...center });
  put(x, data.line, 46, MIDDLE, 480, COLOR.muted, { ...center, weight: 600 });
  if (data.espn !== null) {
    fitted(x, data.espn, MIDDLE, 545, COLOR.soft, { max: 44, min: 30, width: WIDE, ...center });
  }
  if (data.titles !== null) drawTitles(x, titles, data.more);
  foot(x);
}

export function careerCard(data: CareerData): Card {
  return {
    alt: `${APP_NAME} career card. ${data.heading}. ${data.record}. ${data.line}.`,
    fileName: "handcuff-career.png",
    draw: (x) => drawCareer(x, data),
  };
}

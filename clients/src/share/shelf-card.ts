/** Your awards shelf as a picture (issue #2277): each award and how often. */
import type { ShelfOut } from "../core/api.gen";
import { AWARD_KINDS } from "../league/award-words";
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
} from "./canvas";

/** The badges a picture shows: the bad ones only when asked for. */
export const shownBadges = (shelf: ShelfOut, bad: boolean) =>
  shelf.badges.filter((b) => bad || AWARD_KINDS[b.kind]?.bad !== true);

export function shelfCard(shelf: ShelfOut, season: number, bad: boolean): Card {
  const rows = shownBadges(shelf, bad).map((b) => ({
    title: AWARD_KINDS[b.kind]?.title ?? b.kind,
    count: String(b.weeks.length),
  }));
  const team = cleanName(shelf.name) || `Team ${shelf.team}`;
  const said = rows.map((r) => `${r.title}: ${r.count}`).join(". ");
  return {
    alt: `${APP_NAME} awards card. ${season} season. ${team}. ${said}`,
    fileName: "handcuff-awards.png",
    draw: (x) => {
      const wide = WIDTH - 2 * MARGIN;
      background(x, COLOR.surface);
      light(x, { strength: 0.34 });
      put(x, `${season} awards`, 56, MARGIN, 142, COLOR.amber);
      fitted(x, team, MARGIN, 260, COLOR.text, { max: 84, min: 48, width: wide });
      rows.forEach((row, i) => {
        const base = 420 + 130 * i;
        put(x, row.count, 96, MARGIN, base, COLOR.gold);
        const size = { max: 52, min: 34, width: wide - 140, weight: 600 } as const;
        fitted(x, row.title, MARGIN + 140, base - 14, COLOR.soft, size);
      });
      foot(x);
    },
  };
}

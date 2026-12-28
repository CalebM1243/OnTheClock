/** The best possible draft, drawn (#2149): players and points only. No team, manager or
 * league name is ever on it. */
import type { HindsightOut } from "../core/api.gen";
import { marginWords } from "../hindsight/words";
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

const WIDE = WIDTH - 2 * MARGIN;
const FIRST_ROW = 430;
const LAST_ROW = 1180;
/** More picks than this don't read on a picture: the last rounds are left off. */
export const MOST_ROWS = 16;

function rows(x: Ctx, best: HindsightOut): void {
  const shown = best.picks.slice(0, MOST_ROWS);
  const two = shown.length > 8;
  const each = two ? Math.ceil(shown.length / 2) : shown.length;
  const height = Math.min(96, (LAST_ROW - FIRST_ROW) / Math.max(each, 1));
  const width = two ? (WIDE - 40) / 2 : WIDE;
  shown.forEach((pick, i) => {
    const left = MARGIN + (two && i >= each ? width + 40 : 0);
    const base = FIRST_ROW + (i % each) * height + 40;
    put(x, String(pick.round), 34, left, base, COLOR.amber);
    fitted(x, cleanName(pick.best.name), left + 56, base, COLOR.text, {
      max: 46,
      min: 30,
      width: width - 56,
    });
  });
}

function draw(x: Ctx, best: HindsightOut): void {
  background(x);
  put(x, "If I had known", 56, MARGIN, 142, COLOR.amber);
  fitted(x, `${place(best.place)} of ${best.teams}`, MARGIN, 270, COLOR.text, {
    max: 150,
    min: 90,
    width: WIDE,
  });
  const line = `${Math.round(best.points).toLocaleString("en-US")} points, ${marginWords(best)}`;
  fitted(x, line, MARGIN, 344, COLOR.muted, { max: 48, min: 30, width: WIDE, weight: 600 });
  rows(x, best);
  foot(x);
}

export function hindsightCard(best: HindsightOut): Card {
  const names = best.picks.slice(0, MOST_ROWS).map((pick) => cleanName(pick.best.name));
  return {
    alt: `${APP_NAME} card. If I had known: ${place(best.place)} of ${best.teams}, ${marginWords(best)}. ${names.join(", ")}.`,
    fileName: "handcuff-best-draft.png",
    draw: (x) => draw(x, best),
  };
}

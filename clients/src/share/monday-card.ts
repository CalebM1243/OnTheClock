/** "If we drafted today" (issue #3045): your team in this week's Monday mock as one picture.
 * No team's or manager's name; the league's only when the person asks for it. */
import type { MondayDraftOut } from "../core/api.gen";
import { roundPick } from "../core/round-pick";
import { POSITION } from "../site/tokens";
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
} from "./canvas";

const TOP = 270;
const BOTTOM = 1180;
const GAP = 16;
/** Up to this many picks stand in one column. */
const ONE_COLUMN = 8;

const hue = (position: string | null): string =>
  (POSITION as Readonly<Record<string, string>>)[(position ?? "").toLowerCase()] ?? COLOR.line;

function draw(x: Ctx, draft: MondayDraftOut, league: string, day: string): void {
  background(x);
  put(x, "If we drafted today", 92, MARGIN, 150, COLOR.amber);
  const under = [league, day, "one mock out of many"].filter(Boolean).join(" · ");
  fitted(x, under, MARGIN, 212, COLOR.muted, {
    max: 40,
    min: 26,
    width: WIDTH - 2 * MARGIN,
    weight: 600,
  });
  const picks = draft.picks.filter((p) => p.team === draft.me);
  const columns = picks.length > ONE_COLUMN ? 2 : 1;
  const rows = Math.ceil(picks.length / columns);
  const width = (WIDTH - 2 * MARGIN - GAP * (columns - 1)) / columns;
  const height = Math.min((BOTTOM - TOP - GAP * (rows - 1)) / rows, 104);
  picks.forEach((pick, i) => {
    const left = MARGIN + Math.floor(i / rows) * (width + GAP);
    const top = TOP + (i % rows) * (height + GAP);
    box(x, [left, top, width, height], 12, COLOR.raised);
    box(x, [left, top, 10, height], 5, hue(pick.position));
    const words = left + 30;
    const room = width - 46;
    fitted(x, cleanName(pick.name), words, top + height * 0.46, COLOR.text, {
      max: Math.min(44, height * 0.46),
      min: 22,
      width: room,
    });
    const line = [roundPick(pick.pickNo, draft.seats.length), pick.position, pick.nflTeam];
    const size = Math.min(32, height * 0.32);
    put(x, line.filter(Boolean).join(" · "), size, words, top + height * 0.84, COLOR.soft, {
      weight: 600,
    });
  });
  foot(x);
}

export function mondayCard(draft: MondayDraftOut, league: string, day: string): Card {
  const names = draft.picks.filter((p) => p.team === draft.me).map((p) => p.name);
  return {
    alt: `${APP_NAME} mock draft card, ${day}. My team: ${names.join(", ")}.`,
    fileName: "handcuff-monday-mock.png",
    draw: (x) => draw(x, draft, cleanName(league), day),
  };
}

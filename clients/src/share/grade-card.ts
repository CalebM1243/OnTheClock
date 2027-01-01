/** The draft grade card, drawn (issue #1181). Its words are in core/grade-card.ts. */
import { ordinal } from "../core/format";
import type { GradeCardData } from "../core/grade-card";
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

export const SPOTS_NOTE = "Where each spot ranks in the league, on Handcuff's preseason numbers";

const WIDE = WIDTH - 2 * MARGIN;
const BASE = 1050;
const FULL = 230;
const LEAST = 58;
const GAP = 14;
/** As wide as ten columns are: with fewer, they keep this width and leave room. */
const WIDEST = (WIDE - 9 * GAP) / 10;

/** One size for a whole row of words: the largest at which every one fits its column. */
function rowSize(x: Ctx, words: readonly string[], width: number, weight: 600 | 700): number {
  return Math.min(...words.map((word) => fit(x, word, 42, 22, width, weight)[1]));
}

/** One column a lineup spot: the taller, the better that spot ranks in the league. */
function columns(x: Ctx, data: GradeCardData): void {
  const n = data.spots.length;
  const width = Math.min((WIDE - GAP * (n - 1)) / n, WIDEST);
  const room = width - 4;
  const ranks = rowSize(
    x,
    data.spots.map((s) => ordinal(s.rank)),
    room,
    700,
  );
  const names = rowSize(
    x,
    data.spots.map((s) => s.label),
    width + GAP - 4,
    600,
  );
  data.spots.forEach((spot, i) => {
    const share = (data.teams - spot.rank) / Math.max(data.teams - 1, 1);
    const height = LEAST + (FULL - LEAST) * share;
    const left = MARGIN + i * (width + GAP);
    const top = spot.rank <= 3;
    box(x, [left, BASE - height, width, height], 14, top ? COLOR.amber : COLOR.raised);
    const at = left + width / 2;
    const ink = top ? COLOR.ink : COLOR.soft;
    put(x, ordinal(spot.rank), ranks, at, BASE - height + 42, ink, { align: "center" });
    put(x, spot.label, names, at, BASE + 50, COLOR.muted, { align: "center", weight: 600 });
  });
}

export function drawGrade(x: Ctx, data: GradeCardData, team: string): void {
  background(x);
  put(x, data.heading, 56, MARGIN, 142, COLOR.amber);
  fitted(x, team, MARGIN, 236, COLOR.text, { max: 92, min: 56, width: WIDE });
  fitted(x, data.grade, MARGIN - 18, 690, COLOR.amber, { max: 560, min: 300, width: 520 });
  const right = 640;
  const column = WIDTH - MARGIN - right;
  const [first, ...rest] = data.place.split(" team ");
  fitted(x, first ?? "", right, 420, COLOR.text, { max: 112, min: 64, width: column });
  put(x, `team ${rest.join(" ")}`, 46, right, 478, COLOR.muted, { weight: 600 });
  fitted(x, data.chance, right, 638, COLOR.text, { max: 150, min: 90, width: column });
  // "of weekly games won, on paper" takes two lines in this narrow column.
  data.chanceOf.split(/(?<=,) /).forEach((line, i) => {
    const how = { max: 46, min: 30, width: column, weight: 600 } as const;
    fitted(x, line, right, 696 + 48 * i, COLOR.muted, how);
  });
  columns(x, data);
  fitted(x, SPOTS_NOTE, MARGIN, BASE + 104, COLOR.muted, {
    max: 34,
    min: 26,
    width: WIDE,
    weight: 600,
  });
  foot(x);
}

export function gradeCard(data: GradeCardData): Card {
  const team = cleanName(data.team) || "My team";
  return {
    alt: `${APP_NAME} ${data.heading.toLowerCase()} card. ${team}: grade ${data.grade}. ${data.place}. ${data.chance} ${data.chanceOf}.`,
    fileName: "handcuff-draft.png",
    draw: (x) => drawGrade(x, data, team),
  };
}

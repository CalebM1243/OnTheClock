/** The weekly result card (issue #1180): the headline, both teams with their scores and
 * the best own starter. The rule for when there is one is in league/week-result.ts. */
import type { WeekStory } from "../core/api.gen";
import { pts } from "../league/pts";
import type { WeekResult } from "../league/week-result";
import { teamLetters } from "../site/TeamDisc";
import {
  APP_NAME,
  background,
  box,
  cleanName,
  COLOR,
  fit,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  twoLines,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";
import { LEAGUEMATE } from "./rivalry-card";

interface Row {
  readonly name: string;
  readonly score: string;
}

export interface WeekData {
  readonly week: string;
  readonly headline: readonly string[];
  readonly won: boolean;
  readonly mine: Row;
  readonly theirs: Row;
  /** The best own starter; absent when the lineup is not known. */
  readonly star: { readonly name: string; readonly line: string } | null;
}

export function weekData(story: WeekStory, result: WeekResult, leaveOut: boolean): WeekData {
  const { mine, theirs } = result;
  const named = (side: typeof mine): string => cleanName(side.name) || `Team ${side.team}`;
  const best = [...mine.starters].sort((a, b) => b.points - a.points)[0];
  const [ours, other] = result.totals ?? [mine.points, theirs.points];
  const weeks =
    result.totals === null ? `Week ${story.week}` : `Weeks ${story.week - 1} and ${story.week}`;
  const when = result.totals === null ? "" : " this week";
  // Both scores with the same decimals, or 118.6 beside 118.04 reads as a typo.
  const two = [ours, other].some((n) => !n.toFixed(2).endsWith("0"));
  const score = (n: number): string => (two ? n.toFixed(2) : pts(n));
  return {
    week: story.playoff ? `${weeks}, playoffs` : weeks,
    // The week of the final: the champion is what there is to share (issue #2498).
    headline: story.titleWinner
      ? [cleanName(story.titleWinner.name) || `Team ${story.titleWinner.team}`, "won the title"]
      : result.headline,
    won: result.won,
    mine: { name: named(mine), score: score(ours) },
    theirs: { name: leaveOut ? LEAGUEMATE : named(theirs), score: score(other) },
    star:
      best === undefined
        ? null
        : {
            name: cleanName(best.name),
            line: `${pts(best.points)} points${when}, my best starter`,
          },
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const SIDE = (WIDE - 40) / 2;
const DISC = 44;
const NAME = SIDE - 2 * DISC - 20;

/** A team's disc and name: the person's own at the left with the amber ring. */
function team(x: Ctx, name: string, own: boolean): void {
  const at = own ? MARGIN + DISC : WIDTH - MARGIN - DISC;
  const y = 670;
  x.fillStyle = own ? COLOR.amber : COLOR.line;
  x.beginPath();
  x.arc(at, y, DISC, 0, 2 * Math.PI);
  x.fill();
  x.fillStyle = COLOR.raised;
  x.beginPath();
  x.arc(at, y, DISC - 6, 0, 2 * Math.PI);
  x.fill();
  put(x, teamLetters(name), 40, at, y + 14, own ? COLOR.gold : COLOR.soft, { align: "center" });
  const parts = twoLines(x, name, 34, NAME);
  const shown = parts.map((part) => fit(x, part, 54, 34, NAME));
  const size = Math.min(...shown.map(([, each]) => each));
  const left = own ? at + DISC + 20 : at - DISC - 20;
  const first = y + 18 - (parts.length - 1) * 25;
  const align = own ? "left" : "right";
  shown.forEach(([text], i) => put(x, text, size, left, first + 50 * i, COLOR.text, { align }));
}

/** Both scores at one size, side by side; the loser's is dimmed, as on a final card. */
function scores(x: Ctx, data: WeekData): void {
  const both = [data.mine.score, data.theirs.score];
  const size = Math.min(...both.map((score) => fit(x, score, 270, 120, SIDE)[1]));
  const base = 926;
  put(x, data.mine.score, size, MARGIN, base, data.won ? COLOR.text : COLOR.muted);
  put(x, data.theirs.score, size, WIDTH - MARGIN, base, data.won ? COLOR.muted : COLOR.text, {
    align: "right",
  });
}

/** The matchup card's final state: a win is lit in amber, a loss is not. */
export function drawWeek(x: Ctx, data: WeekData): void {
  background(x, COLOR.surface);
  if (data.won) light(x, { strength: 0.5, rays: true });
  put(x, data.week, 64, MARGIN, 192, COLOR.text);
  box(x, [WIDTH - MARGIN - 170, 136, 170, 76], 20, data.won ? COLOR.amber : COLOR.raised);
  put(x, "Final", 48, WIDTH - MARGIN - 85, 191, data.won ? COLOR.ink : COLOR.soft, {
    align: "center",
  });
  const big = { max: 190, min: 90, width: WIDE };
  const color = data.won ? COLOR.gold : COLOR.text;
  data.headline.forEach((line, i) => fitted(x, line, MARGIN, 372 + 172 * i, color, big));
  team(x, data.mine.name, true);
  team(x, data.theirs.name, false);
  scores(x, data);
  if (data.star !== null) {
    box(x, [MARGIN, 966, WIDE, 3], 1, COLOR.line);
    fitted(x, data.star.name, MARGIN, 1050, COLOR.text, { max: 64, min: 44, width: WIDE });
    put(x, data.star.line, 44, MARGIN, 1108, COLOR.muted, { weight: 600 });
  }
  foot(x);
}

export function weekCard(data: WeekData): Card {
  const star = data.star === null ? "" : ` ${data.star.name}, ${data.star.line}.`;
  const score = `${data.mine.name} ${data.mine.score}, ${data.theirs.name} ${data.theirs.score}.`;
  return {
    alt: `${APP_NAME} result card. ${data.week}. ${data.headline.join(" ")}. ${score}${star}`,
    fileName: "handcuff-week.png",
    kind: data.won ? "week-win" : "week-loss",
    draw: (x) => drawWeek(x, data),
  };
}

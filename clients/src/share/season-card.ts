/** The season card (issue #1932): your finish large, your record and points, and up to
 * three awards of your own. A champion's is dark with the title as its headline, so it
 * doesn't look like the amber champion card of Playoff odds. */
import { UNFLATTERING, type SeasonResult } from "../league/season-result";
import { teamFill, teamLetters } from "../site/TeamDisc";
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

export const MOST_AWARDS = 3;

export interface SeasonAward {
  readonly title: string;
  readonly stat: string;
  readonly detail: string;
}

export interface SeasonData {
  readonly season: string;
  readonly team: number;
  readonly name: string;
  readonly headline: string;
  readonly champion: boolean;
  /** Under the headline: what of the record and points it doesn't already say. */
  readonly line: string;
  readonly awards: readonly SeasonAward[];
}

/** A line under the figure on the page starts a sentence on the card. */
const sentence = (text: string): string => `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;

/** The flattering awards and those the person ticked, three at most. A ticked one is never
 * the one that falls off, and they keep the page's order. */
function chosen(result: SeasonResult, ticked: ReadonlySet<string>): readonly SeasonAward[] {
  const wanted = result.awards.filter((a) => !UNFLATTERING.has(a.id) || ticked.has(a.id));
  const first = [...wanted].sort((a, b) => Number(ticked.has(b.id)) - Number(ticked.has(a.id)));
  const kept = new Set(first.slice(0, MOST_AWARDS));
  return wanted
    .filter((a) => kept.has(a))
    .map((a) => ({
      title: a.title,
      stat: a.stat,
      detail: cleanName([a.under && sentence(a.under), a.detail].filter(Boolean).join(" ")),
    }));
}

export function seasonData(result: SeasonResult, ticked: ReadonlySet<string>): SeasonData {
  const headline = result.finish ?? result.record ?? "My season";
  const line = [
    result.finish !== null && result.record !== null ? `Regular season: ${result.record}` : "",
    result.points === null ? "" : `${result.points} points`,
  ];
  return {
    season: result.season === null ? "Season recap" : `${result.season} season`,
    team: result.team,
    name: cleanName(result.name) || `Team ${result.team}`,
    headline,
    champion: result.finish === "Champions",
    line: line.filter(Boolean).join(", "),
    awards: chosen(result, ticked),
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const DISC = 56;
const NAME_LEFT = MARGIN + 2 * DISC + 28;
const NAME_WIDE = WIDTH - MARGIN - NAME_LEFT;

/** The team's disc with the amber ring of your own team, and its name on one or two lines. */
function team(x: Ctx, data: SeasonData): void {
  const at = MARGIN + DISC;
  const y = 256;
  for (const [r, color] of [
    [DISC, COLOR.amber],
    [DISC - 6, teamFill(data.team)],
  ] as const) {
    x.fillStyle = color;
    x.beginPath();
    x.arc(at, y, r, 0, 2 * Math.PI);
    x.fill();
  }
  put(x, teamLetters(data.name), 52, at, y + 18, COLOR.rival, { align: "center" });
  const parts = twoLines(x, data.name, 48, NAME_WIDE);
  const size = Math.min(...parts.map((part) => fit(x, part, 72, 48, NAME_WIDE)[1]));
  const first = y + 22 - (parts.length - 1) * 32;
  parts.forEach((part, i) => {
    const how = { max: size, min: Math.min(size, 48), width: NAME_WIDE };
    fitted(x, part, NAME_LEFT, first + 66 * i, COLOR.text, how);
  });
}

/** The finish as large as it goes: one line, or two when one would be small. */
function headline(x: Ctx, data: SeasonData): void {
  const parts = twoLines(x, data.headline, 150, WIDE);
  const most = parts.length === 1 ? 250 : 170;
  const size = Math.min(...parts.map((part) => fit(x, part, most, 100, WIDE)[1]));
  const color = data.champion ? COLOR.gold : COLOR.text;
  const first = parts.length === 1 ? 560 : 476;
  parts.forEach((part, i) => {
    fitted(x, part, MARGIN, first + 156 * i, color, { max: size, min: size, width: WIDE });
  });
}

/** One award: what for and the figure on a line, what it was under them. */
function award(x: Ctx, one: SeasonAward, top: number): void {
  box(x, [MARGIN, top, WIDE, 3], 1, COLOR.line);
  const [stat, size] = fit(x, one.stat, 60, 36, WIDE / 3);
  put(x, stat, size, WIDTH - MARGIN, top + 68, COLOR.gold, { align: "right" });
  const how = { max: 56, min: 40, width: (WIDE * 2) / 3 - 24 };
  fitted(x, one.title, MARGIN, top + 68, COLOR.text, how);
  const small = { max: 38, min: 32, width: WIDE, weight: 600 } as const;
  fitted(x, one.detail, MARGIN, top + 114, COLOR.muted, small);
}

export function drawSeason(x: Ctx, data: SeasonData): void {
  background(x, COLOR.surface);
  light(x, { strength: data.champion ? 0.55 : 0.3, rays: data.champion });
  put(x, data.season, 56, MARGIN, 142, COLOR.amber);
  team(x, data);
  headline(x, data);
  const small = { max: 56, min: 36, width: WIDE, weight: 600 } as const;
  fitted(x, data.line, MARGIN, 726, COLOR.soft, small);
  data.awards.forEach((one, i) => award(x, one, 772 + 134 * i));
  foot(x);
}

function altOf(data: SeasonData): string {
  const awards = data.awards.map((a) => ` ${a.title}: ${a.stat}. ${a.detail}`.trimEnd());
  const line = data.line === "" ? "" : ` ${data.line}.`;
  return `${APP_NAME} season card. ${data.season}. ${data.name}: ${data.headline}.${line}${awards.join("")}`;
}

export function seasonCard(data: SeasonData): Card {
  return {
    alt: altOf(data),
    fileName: "handcuff-season.png",
    kind: "season",
    draw: (x) => drawSeason(x, data),
  };
}

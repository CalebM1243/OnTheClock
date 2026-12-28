/** The picture of one card of your season (issue #2200): your team, what the card is
 * about, its fact as large as it goes and a few lines under it. */
import { lineText, type StoryCard } from "../season/cards";
import {
  APP_NAME,
  background,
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

export interface StoryData {
  readonly season: string;
  readonly team: string;
  readonly title: string;
  readonly big: string;
  readonly lines: readonly string[];
  readonly id: string;
}

export function storyData(
  card: StoryCard,
  team: string,
  season: number | undefined,
  hideNames: boolean,
): StoryData {
  return {
    season: season === undefined ? "Season recap" : `${season} season`,
    team: cleanName(team),
    title: card.title,
    big: cleanName(card.big),
    lines: card.lines.map((line) => cleanName(lineText(line, hideNames))),
    id: card.id,
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const LINE = 46;

/** A line broken between words onto as many rows as it needs at one size. */
function rows(x: Ctx, text: string): readonly string[] {
  const out: string[] = [];
  let rest = text;
  while (rest !== "") {
    const [first = "", second] = twoLines(x, rest, LINE, WIDE);
    out.push(first);
    rest = second ?? "";
  }
  return out;
}

/** The fact on one line, or two when one would be small. */
function big(x: Ctx, text: string): void {
  const parts = twoLines(x, text, 140, WIDE);
  const most = parts.length === 1 ? 260 : 170;
  const size = Math.min(...parts.map((part) => fit(x, part, most, 90, WIDE)[1]));
  const first = parts.length === 1 ? 600 : 530;
  parts.forEach((part, i) => {
    fitted(x, part, MARGIN, first + 160 * i, COLOR.gold, { max: size, min: size, width: WIDE });
  });
}

export function drawStory(x: Ctx, data: StoryData): void {
  background(x, COLOR.surface);
  light(x, { strength: data.id === "end" ? 0.5 : 0.3, rays: data.id === "end" });
  put(x, data.season, 56, MARGIN, 142, COLOR.amber);
  fitted(x, data.team, MARGIN, 232, COLOR.text, { max: 72, min: 48, width: WIDE });
  fitted(x, data.title, MARGIN, 330, COLOR.soft, { max: 56, min: 40, width: WIDE, weight: 600 });
  if (data.id !== "end") big(x, data.big);
  let y = data.id === "end" ? 450 : 840;
  for (const line of data.lines) {
    for (const row of rows(x, line)) {
      if (y > 1150) break;
      fitted(x, row, MARGIN, y, COLOR.muted, { max: LINE, min: 34, width: WIDE, weight: 600 });
      y += 62;
    }
    y += data.id === "end" ? 34 : 14;
  }
  foot(x);
}

export function storyCard(data: StoryData): Card {
  const said = [data.id === "end" ? "" : data.big, ...data.lines].filter(Boolean).join(" ");
  return {
    alt: `${APP_NAME} season card. ${data.season}. ${data.team}. ${data.title}: ${said}`,
    fileName: `handcuff-season-${data.id}.png`,
    kind: "season",
    draw: (x) => drawStory(x, data),
  };
}

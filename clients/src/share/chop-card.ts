/** A guillotine week's card (issue #1464): who went out, or who is the last one standing,
 * the same news the recap and the group chat text open with. */
import type { WeekStory } from "../core/api.gen";
import { pts } from "../league/pts";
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
import { initials } from "./week-card";

export interface ChopData {
  readonly week: string;
  readonly headline: string;
  readonly champion: boolean;
  readonly teams: readonly { readonly name: string; readonly line: string }[];
  /** "5 teams left.", or "" when there is nothing more to say. */
  readonly foot: string;
  /** The recap's own first line, read out for the picture. */
  readonly lead: string;
}

/** The most teams one card names (two go out at once in the biggest leagues). */
const MOST = 3;

export function chopData(story: WeekStory): ChopData | null {
  const lead = story.recap.lead;
  if (lead === null) return null;
  const low = story.awards.find((a) => a.kind === "low_score");
  const champion = story.champion;
  const marked = champion === null ? story.knockedOut : [champion];
  const teams = marked.length > 0 ? marked : (low?.entries ?? []);
  const left = champion === null ? story.teamsLeft : null;
  return {
    week: `Week ${story.week}`,
    headline:
      champion !== null ? "Last one standing" : marked.length > 0 ? "Knocked out" : "Lowest score",
    champion: champion !== null,
    teams: teams.slice(0, MOST).map((t) => ({
      name: cleanName(t.name) || `Team ${t.team}`,
      line: t.points === null ? "" : `${pts(t.points)} points`,
    })),
    foot: left === null ? "" : `${left} ${left === 1 ? "team" : "teams"} left.`,
    lead,
  };
}

const WIDE = WIDTH - 2 * MARGIN;
const MIDDLE = WIDTH / 2;

function disc(x: Ctx, name: string, y: number, ring: string): void {
  for (const [r, color] of [
    [110, ring],
    [98, COLOR.raised],
  ] as const) {
    x.fillStyle = color;
    x.beginPath();
    x.arc(MIDDLE, y, r, 0, 2 * Math.PI);
    x.fill();
  }
  put(x, initials(name), 90, MIDDLE, y + 32, COLOR.text, { align: "center" });
}

export function drawChop(x: Ctx, data: ChopData): void {
  background(x, COLOR.surface);
  if (data.champion) light(x, { strength: 0.5, rays: true });
  put(x, data.week, 64, MARGIN, 192, COLOR.text);
  const big = { max: 170, min: 90, width: WIDE, align: "center" as const };
  fitted(x, data.headline, MIDDLE, 390, data.champion ? COLOR.gold : COLOR.text, big);
  const [only] = data.teams;
  const alone = data.teams.length === 1;
  if (alone && only !== undefined)
    disc(x, only.name, 590, data.champion ? COLOR.amber : COLOR.line);
  data.teams.forEach((t, i) => {
    const y = alone ? 840 : 580 + 200 * i;
    const name = { max: 96, min: 44, width: WIDE, align: "center" as const };
    fitted(x, t.name, MIDDLE, y, COLOR.text, name);
    put(x, t.line, 52, MIDDLE, y + 72, COLOR.muted, { align: "center", weight: 600 });
  });
  put(x, data.foot, 64, MIDDLE, 1150, COLOR.soft, { align: "center" });
  foot(x);
}

export function chopCard(data: ChopData): Card {
  return {
    alt: `${APP_NAME} week card. ${data.week}. ${data.lead}`,
    fileName: "handcuff-week.png",
    kind: data.champion ? "week-win" : "week-loss",
    draw: (x) => drawChop(x, data),
  };
}

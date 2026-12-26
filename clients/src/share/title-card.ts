/** The title chance card and the champion card (issue #1179), from what the Playoff odds
 * tab already has. Every chance is Handcuff's estimate and the card says so. */
import type { BracketOut, PlayoffOdds } from "../core/api.gen";
import { teamLabel } from "../league/names";
import { chanceWords } from "../league/oddsChart";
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

export const ESTIMATE = "Handcuff's estimate";

export interface ChanceData {
  readonly kind: "chance";
  readonly round: string;
  readonly team: string;
  readonly chance: string;
  readonly goal: "to make the playoffs" | "to win the title";
  readonly note: string | null;
  readonly curve: readonly number[];
  readonly firstWeek: number;
}

export interface ChampionData {
  readonly kind: "champion";
  readonly season: number;
  readonly team: string;
  /** The lowest weekly title chance and its week, when it was 10% or less. */
  readonly low: { readonly chance: string; readonly week: number } | null;
}

export type TitleData = ChanceData | ChampionData;

/** The NFL season a read belongs to: its year, or the one before until July. */
function seasonOf(readAt: string): number {
  const at = new Date(readAt);
  return at.getUTCFullYear() - (at.getUTCMonth() < 6 ? 1 : 0);
}

function championData(odds: PlayoffOdds, team: number, name: string): ChampionData {
  const curve = odds.teams.find((t) => t.team === team)?.title ?? [];
  const low = curve.length === 0 ? 1 : Math.min(...curve);
  const week = odds.weeks[curve.indexOf(low)];
  return {
    kind: "champion",
    season: seasonOf(odds.readAt),
    team: name,
    low: low <= 0.1 && week !== undefined ? { chance: chanceWords(low, false), week } : null,
  };
}

const roundHeading = (round: string): string => `${round.charAt(0).toUpperCase()}${round.slice(1)}`;

function playoffData(
  odds: PlayoffOdds,
  bracket: BracketOut,
  team: number,
  name: string,
): TitleData | null {
  const own = bracket.teams.find((t) => t.team === team);
  if (own === undefined || own.state === "out") return null;
  if (own.state === "champion") return championData(odds, team, name);
  if (Math.round(own.title * 100) === 0) return null;
  const left = bracket.teams.filter((t) => t.state !== "out");
  const best = left.every((t) => t.team === team || t.title < own.title);
  const curve = odds.teams.find((t) => t.team === team)?.title ?? [];
  return {
    kind: "chance",
    round: roundHeading(bracket.round),
    team: name,
    chance: chanceWords(own.title, false),
    goal: "to win the title",
    note: best ? `The best chance of the ${left.length} teams left` : `${left.length} teams left`,
    curve: [...curve, own.title],
    firstWeek: odds.weeks[0] ?? 1,
  };
}

/** What the card says of `team`, or `null` when there is nothing to share: the team is
 * out, its chance rounds to 0, or there are no odds. */
export function titleData(odds: PlayoffOdds, team: number): TitleData | null {
  const name = cleanName(teamLabel(odds.teamNames, team)) || `Team ${team}`;
  if (odds.bracket) return playoffData(odds, odds.bracket, team, name);
  const curve = odds.teams.find((t) => t.team === team)?.playoffs ?? [];
  const now = curve.at(-1);
  const week = odds.weeks.at(-1);
  if (!odds.inSeason || now === undefined || week === undefined) return null;
  if (Math.round(now * 100) === 0) return null;
  return {
    kind: "chance",
    round: `After week ${week}`,
    team: name,
    chance: chanceWords(now, false),
    goal: "to make the playoffs",
    note: null,
    curve,
    firstWeek: odds.weeks[0] ?? 1,
  };
}

const WIDE = WIDTH - 2 * MARGIN;

function chart(x: Ctx, curve: readonly number[], firstWeek: number): void {
  const right = WIDTH - MARGIN - 30;
  const top = 830;
  const base = 1070;
  const max = Math.max(...curve, 0.1);
  const steps = Math.max(curve.length - 1, 1);
  const at = (i: number): number =>
    curve.length === 1 ? right : MARGIN + ((right - MARGIN) * i) / steps;
  const up = (v: number): number => base - (base - top) * (v / max);
  x.strokeStyle = COLOR.line;
  x.lineWidth = 4;
  x.beginPath();
  x.moveTo(MARGIN, base);
  x.lineTo(WIDTH - MARGIN, base);
  x.stroke();
  x.beginPath();
  curve.forEach((v, i) => (i ? x.lineTo(at(i), up(v)) : x.moveTo(at(i), up(v))));
  x.strokeStyle = COLOR.amber;
  x.lineWidth = 12;
  x.lineJoin = "round";
  x.lineCap = "round";
  x.stroke();
  const end = [at(curve.length - 1), up(curve.at(-1) ?? 0)] as const;
  for (const [r, color] of [
    [24, COLOR.surface],
    [17, COLOR.amber],
  ] as const) {
    x.fillStyle = color;
    x.beginPath();
    x.arc(...end, r, 0, 2 * Math.PI);
    x.fill();
  }
  const small = { weight: 600 } as const;
  put(x, `Week ${firstWeek}`, 40, MARGIN, base + 54, COLOR.muted, small);
  put(x, "Now", 40, WIDTH - MARGIN, base + 54, COLOR.muted, { ...small, align: "right" });
  put(x, ESTIMATE, 40, WIDTH / 2, base + 54, COLOR.muted, { ...small, align: "center" });
}

export function drawChance(x: Ctx, data: ChanceData): void {
  background(x, COLOR.surface);
  light(x, { strength: 0.34 });
  put(x, data.round, 56, MARGIN, 142, COLOR.amber);
  fitted(x, data.team, MARGIN, 236, COLOR.text, { max: 92, min: 56, width: WIDE });
  fitted(x, data.chance, MARGIN - 12, 590, COLOR.amber, { max: 420, min: 200, width: WIDE });
  put(x, data.goal, 84, MARGIN, 690, COLOR.text);
  if (data.note !== null) {
    put(x, data.note, 48, MARGIN, 756, COLOR.muted, { weight: 600 });
  }
  chart(x, data.curve, data.firstWeek);
  foot(x);
}

export function drawChampion(x: Ctx, data: ChampionData): void {
  background(x, COLOR.amber);
  light(x, { color: COLOR.amberLight, strength: 1, rays: true });
  const ink = COLOR.ink;
  put(x, `${data.season} season`, 56, MARGIN, 142, ink);
  fitted(x, "Champions", MARGIN - 8, 400, ink, { max: 300, min: 150, width: WIDE });
  if (data.low === null) {
    fitted(x, data.team, MARGIN, 700, ink, { max: 200, min: 80, width: WIDE });
  } else {
    fitted(x, data.team, MARGIN, 540, ink, { max: 120, min: 64, width: WIDE });
    fitted(x, data.low.chance, MARGIN - 12, 940, ink, { max: 380, min: 200, width: WIDE });
    const line = { max: 70, min: 44, width: WIDE, weight: 600 } as const;
    fitted(x, `was our title chance in week ${data.low.week}.`, MARGIN, 1030, ink, line);
    fitted(x, "We won it anyway.", MARGIN, 1106, ink, line);
  }
  foot(x, true);
}

function altOf(data: TitleData): string {
  if (data.kind === "champion") {
    const low =
      data.low === null
        ? ""
        : ` ${data.low.chance} was our title chance in week ${data.low.week}. We won it anyway.`;
    return `${APP_NAME} champion card. ${data.season} season champions: ${data.team}.${low}`;
  }
  const note = data.note === null ? "" : ` ${data.note}.`;
  return `${APP_NAME} chance card. ${data.round}. ${data.team}: ${data.chance} ${data.goal}.${note} ${ESTIMATE}.`;
}

export function titleCard(data: TitleData): Card {
  return {
    alt: altOf(data),
    fileName: data.kind === "champion" ? "handcuff-champions.png" : "handcuff-chance.png",
    kind:
      data.kind === "champion"
        ? "champion"
        : data.goal === "to win the title"
          ? "title-chance"
          : "playoff-chance",
    draw: (x) => (data.kind === "champion" ? drawChampion(x, data) : drawChance(x, data)),
  };
}

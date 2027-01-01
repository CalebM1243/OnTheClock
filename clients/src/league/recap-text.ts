/**
 * The season recap's awards, worked out from whatever sections of the league page have
 * data. Pure: no browser, no server. Every section is optional, and an award whose data
 * is missing is left out, so the page grows as the other sections arrive.
 *
 * Teams are display names only (never league ids or league names), so the shared text
 * carries nothing that identifies the league beyond what the person chooses to post.
 */
import { plural } from "./plural";
import type { CardPlayerOut, TransactionCard } from "../core/api.gen";
import { aboutEven, hasExtras } from "./insights";
import type { Finish } from "./finish";

/** Points a team's bench scored above what its starters did, summed over the season. */
export interface BenchRegret {
  readonly team: string;
  /** The team's number in the league. */
  readonly teamNo?: number;
  readonly pointsLeft: number;
  /** Games lost that a better lineup would have won. */
  readonly winsCost: number;
}

/** A team's record against what its scores earn against every team every week. */
export interface Luck {
  readonly team: string;
  /** The team's number in the league. */
  readonly teamNo?: number;
  readonly wins: number;
  readonly expectedWins: number;
}

/** A team's regular-season record and points. */
export interface SeasonRecord {
  readonly team: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  readonly pointsFor: number;
}

/** A draft pick's real points against what its draft slot usually returns. */
export interface DraftPickResult {
  readonly team: string;
  /** The team's number in the league. */
  readonly teamNo?: number;
  readonly player: string;
  /** Himself, for his view, where the server said his id. */
  readonly man?: CardPlayerOut;
  readonly round: number;
  /** Season points above (positive) or below (negative) the slot's expectation. */
  readonly surplus: number;
}

export interface RecapInput {
  /** The NFL season graded, when the server said. */
  readonly season?: number;
  readonly transactions?: TransactionCard;
  readonly bench?: readonly BenchRegret[];
  readonly luck?: readonly Luck[];
  readonly draft?: readonly DraftPickResult[];
  /** How the league ended, once it has. */
  readonly finish?: Finish | null;
  /** The season is over, and how yours ended: set where the finish alone can't say
   * (guillotine leagues and leagues without playoffs have none). */
  readonly ended?: SeasonEnd | null;
  readonly records?: readonly SeasonRecord[];
  /** Display name for a team number in the transactions card. */
  readonly teamName?: (team: number) => string;
}

/** How your finished season ended, in words; `null` when the league can't say. */
export interface SeasonEnd {
  readonly words: string | null;
}

export type AwardTone = "gold" | "red" | "green" | "blue" | "violet";

export interface Award {
  readonly id: string;
  readonly title: string;
  readonly tone: AwardTone;
  readonly winner: string;
  /** The winner's number in the league, when known: it picks the disc's color. */
  readonly team?: number;
  readonly stat: string;
  /** Small under the figure: what would make it too wide beside the name. */
  readonly under?: string;
  readonly detail: string;
  /** The players the detail names. */
  readonly named?: readonly CardPlayerOut[];
  /** The person's own team: its disc wears the ring. */
  readonly mine?: string;
}

const signed = (value: number, unit: string): string =>
  `${value > 0 ? "+" : ""}${value.toFixed(1)} ${unit}`;

function maxBy<T>(items: readonly T[], key: (item: T) => number): T | undefined {
  let best: T | undefined;
  for (const item of items) if (best === undefined || key(item) > key(best)) best = item;
  return best;
}

type Namer = (team: number) => string;
type Maybe = Award | undefined;

function tradeAwards(card: TransactionCard, name: Namer): Maybe[] {
  const sides: { week: number; side: Side; even: boolean }[] = [];
  for (const move of card.moves) {
    if (move.kind !== "trade" || move.winner === null || hasExtras(move)) continue;
    const even = aboutEven(move);
    for (const side of move.sides) sides.push({ week: move.week, side, even });
  }
  const best = maxBy(sides, (e) => e.side.gain);
  const worst = maxBy(
    sides.filter((e) => !e.even),
    (e) => -e.side.gain,
  );
  return [bestTrade(best?.week, best?.side, name), worstTrade(worst?.week, worst?.side, name)];
}

type Side = TransactionCard["moves"][number]["sides"][number];

function bestTrade(week: number | undefined, side: Side | undefined, name: Namer): Maybe {
  if (week === undefined || side === undefined || side.gain <= 0) return undefined;
  return {
    id: "best-trade",
    title: "Best trade",
    tone: "gold",
    winner: name(side.team),
    team: side.team,
    stat: signed(side.gain, "pts"),
    detail: sentence(
      `Week ${week}: got ${side.gets.join(", ") || "nothing"} for ${side.gives.join(", ") || "nothing"}`,
    ),
    named: [...(side.getsPlayers ?? []), ...(side.givesPlayers ?? [])],
  };
}

/** Ends with one full stop, also after a name that has its own ("Jr."). */
function sentence(text: string): string {
  return text.endsWith(".") ? text : `${text}.`;
}

function worstTrade(week: number | undefined, side: Side | undefined, name: Namer): Maybe {
  if (week === undefined || side === undefined || side.gain >= 0) return undefined;
  return {
    id: "worst-trade",
    title: "Worst trade",
    tone: "red",
    winner: name(side.team),
    team: side.team,
    stat: signed(side.gain, "pts"),
    detail: sentence(
      `Week ${week}: got ${side.gets.join(", ") || "nothing"} for ${side.gives.join(", ") || "nothing"}`,
    ),
    named: [...(side.getsPlayers ?? []), ...(side.givesPlayers ?? [])],
  };
}

function pickupAward(card: TransactionCard, name: Namer): Maybe {
  const pick = maxBy(
    card.moves.filter((m) => m.kind !== "trade" && (m.sides[0]?.gets.length ?? 0) > 0),
    (m) => m.swing,
  );
  const side = pick?.sides[0];
  if (pick === undefined || side === undefined || pick.swing <= 0) return undefined;
  return {
    id: "best-pickup",
    title: "Best waiver pickup",
    tone: "green",
    winner: name(side.team),
    team: side.team,
    stat: signed(pick.swing, "pts"),
    detail: sentence(`Week ${pick.week}: picked up ${side.gets.join(", ")}`),
    named: side.getsPlayers ?? [],
  };
}

function marketAwards(card: TransactionCard, name: Namer): Maybe[] {
  const market = maxBy(card.teams, (t) => t.total);
  const busy = maxBy(card.teams, (t) => t.moves);
  return [
    market !== undefined && market.total > 0
      ? {
          id: "market",
          title: "Played the market best",
          tone: "blue",
          winner: name(market.team),
          team: market.team,
          stat: signed(market.total, "pts"),
          detail: `${plural(market.moves, "move")}, trades and pickups together.`,
        }
      : undefined,
    busy !== undefined && busy.moves >= 3
      ? {
          id: "busiest",
          title: "Most active manager",
          tone: "violet",
          winner: name(busy.team),
          team: busy.team,
          stat: plural(busy.moves, "move"),
          detail: "Changed their roster more than anyone.",
        }
      : undefined,
  ];
}

/** The champion and your own finish, ahead of the awards. */
function finishAwards(input: RecapInput, name: Namer): Maybe[] {
  const { finish } = input;
  if (!finish) return [];
  const shown = (team: number): { stat: string; detail: string } => {
    const r = input.records?.find((x) => x.team === team);
    if (r === undefined) return { stat: "", detail: "" };
    return {
      stat: `${r.wins}-${r.losses}${r.ties > 0 ? `-${r.ties}` : ""}`,
      detail: `${r.pointsFor.toFixed(1)} points in the regular season.`,
    };
  };
  const { champion, mine } = finish;
  return [
    {
      id: "champion",
      title: "Champion",
      tone: "gold",
      winner: input.teamName ? name(champion.team) : champion.name,
      team: champion.team,
      // Your own title is one card, not two that say the same.
      ...(mine?.team === champion.team ? { mine: name(champion.team) } : {}),
      ...shown(champion.team),
    },
    mine === null || mine.team === champion.team
      ? undefined
      : {
          id: "your-season",
          title: "Your season",
          tone: "blue",
          winner: mine.state,
          team: mine.team,
          mine: name(mine.team),
          ...shown(mine.team),
        },
  ];
}

function benchAward(bench: readonly BenchRegret[]): Maybe {
  const worst = maxBy(bench, (b) => b.pointsLeft);
  if (worst === undefined || worst.pointsLeft <= 0) return undefined;
  return {
    id: "bench",
    title: "Most bench points wasted",
    tone: "red",
    winner: worst.team,
    ...(worst.teamNo === undefined ? {} : { team: worst.teamNo }),
    stat: `${worst.pointsLeft.toFixed(1)} pts`,
    detail:
      worst.winsCost > 0 ? `Cost ${worst.winsCost} win${worst.winsCost === 1 ? "" : "s"}.` : "",
  };
}

function luckAward(luck: readonly Luck[], sign: 1 | -1): Maybe {
  const pick = maxBy(luck, (l) => sign * (l.wins - l.expectedWins));
  if (pick === undefined || sign * (pick.wins - pick.expectedWins) <= 0) return undefined;
  return {
    id: sign === 1 ? "luckiest" : "unluckiest",
    title: sign === 1 ? "Luckiest team" : "Unluckiest team",
    tone: sign === 1 ? "green" : "blue",
    winner: pick.team,
    ...(pick.teamNo === undefined ? {} : { team: pick.teamNo }),
    stat: plural(pick.wins, "win"),
    under: `earned ${pick.expectedWins.toFixed(1)}`,
    detail:
      sign === 1
        ? "More wins than their scores earned."
        : "Record against what their scores deserved.",
  };
}

function draftAward(draft: readonly DraftPickResult[], sign: 1 | -1): Maybe {
  const pick = maxBy(draft, (d) => sign * d.surplus);
  if (pick === undefined || sign * pick.surplus <= 0) return undefined;
  return {
    id: sign === 1 ? "steal" : "bust",
    title: sign === 1 ? "Draft steal" : "Draft bust",
    tone: sign === 1 ? "gold" : "red",
    winner: pick.team,
    ...(pick.teamNo === undefined ? {} : { team: pick.teamNo }),
    stat: signed(pick.surplus, "pts"),
    detail: `${pick.player}, round ${pick.round}.`,
    ...(pick.man === undefined ? {} : { named: [pick.man] }),
  };
}

/** The recap's awards, in the order they read best. Empty if nothing has data yet. */
export function buildAwards(input: RecapInput): Award[] {
  const name = input.teamName ?? ((team: number): string => `Team ${team}`);
  const card = input.transactions;
  const all: Maybe[] = [
    ...finishAwards(input, name),
    ...(card === undefined ? [] : tradeAwards(card, name)),
    ...(card === undefined ? [] : [pickupAward(card, name)]),
    ...(card === undefined ? [] : marketAwards(card, name)),
    benchAward(input.bench ?? []),
    luckAward(input.luck ?? [], -1),
    luckAward(input.luck ?? [], 1),
    draftAward(input.draft ?? [], 1),
    draftAward(input.draft ?? [], -1),
  ];
  return all.filter((a): a is Award => a !== undefined);
}

/** The awards as plain text for pasting into a group chat. "Your season" would be anyone's
 * there, so that line is under the team's name. */
export function recapText(awards: readonly Award[]): string {
  const lines = awards.map((a) => {
    const figure = [a.stat, a.under].filter(Boolean).join(", ");
    const title = a.id === "your-season" ? (a.mine ?? a.title) : a.title;
    return `${title}: ${a.winner}${figure ? ` (${figure})` : ""}${a.detail ? ` ${a.detail}` : ""}`;
  });
  return ["Season recap", "", ...lines].join("\n");
}

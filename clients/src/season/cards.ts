/** Your season as a few cards, worked out from what the recap already reads (issue #2200).
 * Only what is known: a card without its fact is left out, and with fewer than five there
 * is nothing to offer. Pure: no browser, no server. */
import { plural } from "../league/plural";
import type { RecapInput } from "../league/recap-text";
import { seasonGames, type SeasonGame } from "../league/season-games";

export const FEWEST_CARDS = 5;

export interface Line {
  readonly text: string;
  /** Another team the line names: a picture can leave the name out. */
  readonly against?: string;
}

export interface StoryCard {
  readonly id: string;
  /** What the card is about: "Your best week". */
  readonly title: string;
  /** The fact, large: a number, a player or how you finished. */
  readonly big: string;
  readonly lines: readonly Line[];
  /** The card in a few words, for the last card. */
  readonly short: string;
}

interface Mine {
  readonly input: RecapInput;
  readonly you: number;
  readonly name: (team: number) => string;
  readonly games: readonly SeasonGame[];
}

/** A name a line holds, and the line with it left out. */
export const OTHER_TEAM = "another team";
export const lineText = (line: Line, hideNames: boolean): string =>
  hideNames && line.against !== undefined ? line.text.replace(line.against, OTHER_TEAM) : line.text;

const recordOf = ({ input, you }: Mine): string | null => {
  const row = input.records?.find((r) => r.team === you);
  if (row === undefined) return null;
  return [row.wins, row.losses, ...(row.ties > 0 ? [row.ties] : [])].join("-");
};

const pointsOf = ({ input, you }: Mine): number | null =>
  input.records?.find((r) => r.team === you)?.pointsFor ?? null;

const regretOf = ({ input, you }: Mine) =>
  input.transactions?.regret?.teams.find((t) => t.team === you);

/** How it ended, in words. */
function endedAs({ input, you }: Mine): string | null {
  if (input.finish?.champion.team === you) return "Champions";
  const state = input.finish?.mine?.team === you ? input.finish.mine.state : null;
  return state ?? input.ended?.words ?? null;
}

function finishCard(mine: Mine): StoryCard | null {
  const { input, you } = mine;
  const ended = endedAs(mine);
  const record = recordOf(mine);
  const points = pointsOf(mine);
  // A bad season leads with what went right: the wins.
  const wins = input.records?.find((r) => r.team === you)?.wins;
  const missed = ended === "Missed the playoffs" && wins !== undefined;
  const big = missed ? plural(wins, "win") : (ended ?? record);
  if (big === null) return null;
  const lines: Line[] = [];
  if (record !== null && big !== record) lines.push({ text: `Record ${record}.` });
  if (points !== null) lines.push({ text: `${points.toFixed(1)} points scored.` });
  return {
    id: "finish",
    title: "How your season ended",
    big,
    lines,
    short: record === null || big === record ? big : `${big}, ${record}`,
  };
}

/** The week nobody in the league beat you in, when that was so. */
function topOfLeague(input: RecapInput, week: number, points: number): boolean {
  const all = input.transactions?.regret?.teams ?? [];
  return (
    all.length > 1 && all.every((t) => t.weeks.every((w) => w.week !== week || w.actual <= points))
  );
}

/** A team's highest week, and whether nobody in the league scored more in it. */
export function bestWeekOf(
  input: RecapInput,
  you: number,
): { readonly week: number; readonly points: number; readonly top: boolean } | null {
  const weeks = input.transactions?.regret?.teams.find((t) => t.team === you)?.weeks ?? [];
  const best = [...weeks].sort((a, b) => b.actual - a.actual)[0];
  if (best === undefined || best.actual <= 0) return null;
  const { week, actual: points } = best;
  return { week, points, top: topOfLeague(input, week, points) };
}

function bestWeek({ input, you }: Mine): StoryCard | null {
  const best = bestWeekOf(input, you);
  if (best === null) return null;
  const points = best.points.toFixed(1);
  return {
    id: "best-week",
    title: "Your best week",
    big: points,
    lines: [
      { text: `Points in week ${best.week}.` },
      ...(best.top ? [{ text: "The most in your league that week." }] : []),
    ],
    short: `Best week: ${points} points (week ${best.week})`,
  };
}

const myPicks = ({ input, you }: Pick<Mine, "input" | "you">) =>
  (input.draft ?? []).filter((d) => d.teamNo === you);

function bestPickOf(mine: Mine) {
  const pick = [...myPicks(mine)].sort((a, b) => b.surplus - a.surplus)[0];
  return pick !== undefined && pick.surplus > 0 ? pick : undefined;
}

function bestPick(mine: Mine): StoryCard | null {
  const pick = bestPickOf(mine);
  if (pick === undefined) return null;
  return {
    id: "best-pick",
    title: "Your best draft pick",
    big: pick.player,
    lines: [
      {
        text: `Round ${pick.round}: ${pick.surplus.toFixed(1)} points more than that pick usually returns.`,
      },
    ],
    short: `Best pick: ${pick.player}`,
  };
}

function bestPickup({ input, you }: Mine): StoryCard | null {
  const moves = (input.transactions?.moves ?? []).filter(
    (m) => m.kind !== "trade" && m.sides[0]?.team === you && m.sides[0].gets.length > 0,
  );
  const best = [...moves].sort((a, b) => b.swing - a.swing)[0];
  const got = best?.sides[0]?.gets.join(", ");
  if (best === undefined || got === undefined || best.swing <= 0) return null;
  return {
    id: "pickup",
    title: "Your best pickup",
    big: got,
    lines: [
      {
        text: `Picked up in week ${best.week}: ${best.swing.toFixed(1)} points more to your lineup.`,
      },
    ],
    short: `Best pickup: ${got}`,
  };
}

/** The weeks before the team's last one that its lineups weren't read for. */
export function missingWeeks(weeks: readonly { readonly week: number }[]): readonly number[] {
  const had = new Set(weeks.map((w) => w.week));
  const last = Math.max(0, ...had);
  return Array.from({ length: last }, (_, i) => i + 1).filter((week) => !had.has(week));
}

/** More weeks missing than this, and nobody can be called your best. */
const MOST_MISSING = 2;

/** How he came to be on your team, when the draft or a move says. */
function howYouGotHim({ input, you }: Mine, name: string): Line | null {
  const move = (input.transactions?.moves ?? []).find((m) =>
    m.sides.some((s) => s.team === you && s.gets.includes(name)),
  );
  if (move !== undefined) {
    const how = move.kind === "trade" ? "Came in a trade" : "Picked up";
    return { text: `${how} in week ${move.week}.` };
  }
  const pick = myPicks({ input, you }).find((d) => d.player === name);
  return pick === undefined ? null : { text: `Drafted in round ${pick.round}.` };
}

/** Who scored the most while in your starting lineup. */
function bestMan(mine: Mine): StoryCard | null {
  const row = regretOf(mine);
  const man = row?.bestMan;
  const missing = missingWeeks(row?.weeks ?? []);
  if (man === undefined || missing.length > MOST_MISSING) return null;
  const got = howYouGotHim(mine, man.name);
  const starts = plural(man.starts, "start");
  return {
    id: "best-man",
    title: "Your best player",
    big: man.name,
    lines: [
      { text: `${man.points.toFixed(1)} points in ${starts} for you, in the regular season.` },
      ...(got === null ? [] : [got]),
      ...(missing.length === 0 ? [] : [{ text: `Not counted: week ${missing.join(" and ")}.` }]),
    ],
    short: `Best player: ${man.name}`,
  };
}

function closeGames(mine: Mine): StoryCard | null {
  const margin = (g: SeasonGame): number => Math.abs(g.points - g.against);
  const narrowest = (result: "W" | "L"): SeasonGame | undefined =>
    mine.games.filter((g) => g.result === result).sort((a, b) => margin(a) - margin(b))[0];
  const won = narrowest("W");
  const lost = narrowest("L");
  const first = won ?? lost;
  if (first === undefined) return null;
  const line = (g: SeasonGame, word: string): Line => {
    const against = mine.name(g.opponent);
    return {
      text: `${word} by ${margin(g).toFixed(1)} against ${against} in week ${g.week}.`,
      against,
    };
  };
  return {
    id: "close",
    title: won && lost ? "Closest win, hardest loss" : won ? "Closest win" : "Hardest loss",
    big: margin(first).toFixed(1),
    lines: [...(won ? [line(won, "Won")] : []), ...(lost ? [line(lost, "Lost")] : [])],
    short: `${won ? "Closest win" : "Hardest loss"}: ${margin(first).toFixed(1)} points`,
  };
}

/** Half a win either way is luck worth a word; less is what the scores earned. */
const LUCK = 0.5;

function luck({ input, you }: Mine): StoryCard | null {
  const row = input.transactions?.luck?.teams.find((t) => t.team === you);
  if (row === undefined) return null;
  const off = row.wins - row.expectedWins;
  const big = off >= LUCK ? "Lucky" : off <= -LUCK ? "Unlucky" : "Fair";
  const said =
    off >= LUCK
      ? "The schedule was on your side."
      : off <= -LUCK
        ? "The schedule owed you."
        : "Your record is about what your scores earned.";
  return {
    id: "luck",
    title: "Your luck",
    big,
    lines: [
      { text: `${plural(row.wins, "win")}; your scores earned ${row.expectedWins.toFixed(1)}.` },
      { text: said },
    ],
    short: `Luck: ${big.toLowerCase()}`,
  };
}

/** Best ball sets its own lineup, so nothing was left on its bench. */
function bench(mine: Mine): StoryCard | null {
  const row = regretOf(mine);
  if (row === undefined || mine.input.transactions?.regret?.bestBall === true) return null;
  const lost = row.winsLost;
  return {
    id: "bench",
    title: "Points left on the bench",
    big: row.regret.toFixed(1),
    lines: [
      {
        text:
          lost > 0
            ? `A lineup set in hindsight would have won ${plural(lost, "more game")}.`
            : "None of it cost you a game.",
      },
    ],
    short: `Left on the bench: ${row.regret.toFixed(1)} points`,
  };
}

function beatMost(mine: Mine): StoryCard | null {
  const wins = new Map<number, number>();
  for (const g of mine.games) {
    if (g.result === "W") wins.set(g.opponent, (wins.get(g.opponent) ?? 0) + 1);
  }
  const [team, times] = [...wins].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0] ?? [];
  if (team === undefined || times === undefined || times < 2) return null;
  const against = mine.name(team);
  return {
    id: "beat",
    title: "The team you beat most",
    big: `${times} wins`,
    lines: [{ text: `Over ${against}.`, against }],
    short: `Beat one team ${times} times`,
  };
}

const MAKERS = [
  finishCard,
  bestWeek,
  bestPick,
  bestPickup,
  bestMan,
  closeGames,
  luck,
  bench,
  beatMost,
];

/** The last card's lines, in the order worth keeping when there are more than five. */
const SUMMED = ["finish", "best-week", "best-pick", "pickup", "bench", "close", "best-man", "luck"];

function endCard(mine: Mine, cards: readonly StoryCard[]): StoryCard {
  const lines = SUMMED.flatMap((id) => cards.filter((c) => c.id === id))
    .slice(0, 5)
    .map((c) => ({ text: c.short }));
  return { id: "end", title: "Your season", big: mine.name(mine.you), lines, short: "" };
}

/** The cards in the order they are shown, the summary last; empty when there are too few
 * facts for them to be worth it. */
export function storyCards(input: RecapInput, you: number): readonly StoryCard[] {
  const card = input.transactions;
  const name = input.teamName ?? ((team: number): string => `Team ${team}`);
  const games = seasonGames(card?.regret).get(you) ?? [];
  const mine: Mine = { input, you, name, games };
  const cards = MAKERS.map((make) => make(mine)).filter((c): c is StoryCard => c !== null);
  if (cards.length + 1 < FEWEST_CARDS) return [];
  return [...cards, endCard(mine, cards)];
}

/** Whether the season is over: a champion is decided, or a league without a bracket says so. */
export const isOver = (input: RecapInput): boolean => Boolean(input.finish ?? input.ended);

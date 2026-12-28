/**
 * The league pages as plain text for a group chat (issue #2315): a first line with the league
 * and week, a line a team, and the page's address. Pure. No tabs and no aligned columns:
 * messages use letters of different widths. Names come unmarked, so "(you)" is never sent.
 */
import type { LuckTeamOut, OddsTeamOut, PlayoffOdds, PowerTeamOut } from "../core/api.gen";
import { percent } from "./oddsChart";
import { teamLabel } from "./names";
import { signed } from "./signed-wins";

type Label = (team: number) => string;

export interface ChatHead {
  /** The league's name, where the page knows it. */
  readonly league: string | null;
  /** The page's own address, with nothing of the person's in it. */
  readonly address: string;
}

/** What a page needs for its button: the league's name, and team names without "(you)". */
export interface ChatFacts {
  readonly league: string | null;
  readonly label: (team: number) => string;
}

const LONGEST = 30;

/** One line, cut at 30 letters. */
export function chatName(name: string): string {
  const letters = Array.from(name.replace(/\s+/g, " ").trim());
  return letters.length > LONGEST
    ? `${letters.slice(0, LONGEST).join("").trimEnd()}…`
    : letters.join("");
}

function message(head: ChatHead, title: string, lines: readonly string[]): string {
  const league = head.league === null ? "" : chatName(head.league);
  const first =
    league === "" ? title.charAt(0).toUpperCase() + title.slice(1) : `${league}: ${title}`;
  return [first, ...lines, head.address].join("\n");
}

const weeksWord = (weeks: number): string => `${weeks} ${weeks === 1 ? "week" : "weeks"}`;

/** `teams` in the order the page shows them; `held` is the week of "If scores hold". */
export function standingsText(
  head: ChatHead,
  teams: readonly LuckTeamOut[],
  label: Label,
  week: {
    readonly after: number;
    readonly held?: number | null;
    readonly champion?: number | null;
  },
): string {
  const title = week.held
    ? `standings, week ${week.held} if scores hold`
    : `standings after ${weeksWord(week.after)}`;
  const lines = teams.map((team, at) => {
    const record = `${team.wins}-${team.losses}${team.ties > 0 ? `-${team.ties}` : ""}`;
    // As the Standings page writes points, so the two can't differ.
    const points = team.pointsFor.toLocaleString("en-US", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    });
    return `${at + 1}. ${chatName(label(team.team))} ${record}, ${points} pts`;
  });
  const won = week.champion;
  const first = won === null || won === undefined ? [] : [`Champion: ${chatName(label(won))}`];
  return message(head, title, [...first, ...lines]);
}

function moved(team: PowerTeamOut): string {
  if (team.previousRank === null || team.movement === 0) return "";
  return team.movement > 0 ? ` (up ${team.movement})` : ` (down ${-team.movement})`;
}

export function powerText(head: ChatHead, teams: readonly PowerTeamOut[], week: number): string {
  const lines = [...teams]
    .sort((a, b) => a.rank - b.rank)
    .map((team) => `${team.rank}. ${chatName(team.name)}${moved(team)}`);
  return message(head, `power rankings after week ${week}`, lines);
}

const latest = (values: readonly number[]): number => values.at(-1) ?? 0;

/** "in" and "out" only once every game is played: the odds are simulated. */
function playoffWords(chance: number, settled: boolean): string {
  if (settled && chance <= 0) return "out";
  if (settled && chance >= 1) return "in";
  return `${percent(chance, settled)} playoffs`;
}

function seasonLine(name: string, team: OddsTeamOut, settled: boolean): string {
  const playoffs = playoffWords(latest(team.playoffs), settled);
  if (playoffs === "out") return `${name} out`;
  return `${name} ${playoffs}, ${percent(latest(team.title))} title`;
}

/** Best chance first. Once the playoffs have started, the title chance from the bracket. */
export function oddsText(head: ChatHead, odds: PlayoffOdds): string {
  const name = (team: number): string => chatName(teamLabel(odds.teamNames, team));
  const bracket = odds.bracket;
  if (bracket) {
    const lines = [...bracket.teams]
      .sort((a, b) => b.title - a.title)
      .map((team) => {
        if (team.state === "champion") return `${name(team.team)}: champion`;
        if (team.state === "out") return `${name(team.team)} out`;
        return `${name(team.team)} ${percent(team.title)} title`;
      });
    return message(head, "title odds", lines);
  }
  const lines = [...odds.teams]
    .sort((a, b) => latest(b.playoffs) - latest(a.playoffs) || latest(b.title) - latest(a.title))
    .map((team) => seasonLine(name(team.team), team, !odds.inSeason));
  return message(head, `playoff odds after week ${latest(odds.weeks)}`, lines);
}

/** The three luckiest and the three unluckiest, in wins. */
export function luckText(
  head: ChatHead,
  teams: readonly LuckTeamOut[],
  label: Label,
  weeks: number,
): string {
  const ordered = [...teams].sort((a, b) => b.luck - a.luck);
  const line = (team: LuckTeamOut): string =>
    `${chatName(label(team.team))} ${signed(team.luck)} wins`;
  const lucky = ordered.slice(0, 3);
  const unlucky = ordered.slice(lucky.length).slice(-3).reverse();
  return message(head, `luck after ${weeksWord(weeks)}`, [
    "Luckiest:",
    ...lucky.map(line),
    "Unluckiest:",
    ...unlucky.map(line),
  ]);
}

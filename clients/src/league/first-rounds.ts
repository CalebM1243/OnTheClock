/**
 * "Your first six rounds, many times" (issue #2379): asking the server to play them
 * (`POST /api/v1/practice/first-rounds`, docs/PRACTICE.md), and counting on the page who was
 * taken in each round.
 */
import type { FirstRoundsOut, TookOut } from "../core/api.gen";
import {
  call,
  DEFAULT_SETTINGS,
  espnLeagues,
  leagueRead,
  type Client,
  type PracticeSettings,
} from "../practice/load";
import { teamOf } from "../practice/team-of";

/** Whose draft to play: the league the page is about. `spot`: the person's, 0 unknown. */
export interface Asked {
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  readonly user: string;
  readonly spot: number;
  readonly teams: number;
}

export type Readied =
  | { readonly ok: true; readonly settings: PracticeSettings }
  | { readonly ok: false; readonly message: string };

export const NO_TEAM =
  "We couldn't tell which team is yours. Practice in this league to choose it.";

/** The settings to play: the league's own, with the person's team and spot. An ESPN league
 * is asked for first, which brings the account's saved read of it to hand. */
export async function settingsFor(client: Client, asked: Asked): Promise<Readied> {
  const spot = asked.spot > 0 ? { slot: asked.spot } : {};
  if (asked.platform === "espn") {
    const listed = await espnLeagues(client);
    if (!listed.ok) return { ok: false, message: listed.message };
    return {
      ok: true,
      settings: { ...DEFAULT_SETTINGS, ...spot, espnLeague: asked.leagueId },
    };
  }
  const read = await leagueRead(client, asked.leagueId);
  if (!read.ok) return { ok: false, message: read.message };
  const team = teamOf(read.value.teams, asked.user);
  if (team === null) return { ok: false, message: NO_TEAM };
  return {
    ok: true,
    settings: { ...DEFAULT_SETTINGS, ...spot, sleeperLeague: asked.leagueId, team },
  };
}

export const askFirstRounds = (client: Client, settings: PracticeSettings) =>
  call<FirstRoundsOut>(client, "/first-rounds", "POST", settings);

/** Tells the server to stop playing them. */
export const stopFirstRounds = (client: Client) => call<null>(client, "/first-rounds", "DELETE");

/** How long to wait before asking again. The drafts are mostly played within half a minute,
 * so ask often for that long (an answer that only says how far it is costs nothing), then
 * less and less, at most every 15 seconds. */
export const pauseAfter = (asks: number): number =>
  asks < QUICK_ASKS ? QUICK_MS : Math.min(15_000, QUICK_MS * 1.4 ** (asks - QUICK_ASKS + 1));
export const QUICK_MS = 1_500;
export const QUICK_ASKS = 20;
/** The page stops asking after this long. */
export const GIVE_UP_MS = 5 * 60_000;

export type Runs = FirstRoundsOut["runs"];

/** A player taken in a round: the drafts narrow to those where he was. */
export interface Choice {
  readonly round: number;
  readonly playerId: string;
}

export interface Row {
  readonly round: number;
  /** The drafts this round is counted over. */
  readonly of: number;
  /** The players most often taken, the most first, each with in how many drafts. */
  readonly top: readonly { readonly player: TookOut; readonly times: number }[];
}

export const SHOWN_PER_ROUND = 3;

const had = (run: Runs[number], choice: Choice): boolean =>
  run.picks.some((p) => p.round === choice.round && p.playerId === choice.playerId);

function topOf(runs: Runs, round: number): Row["top"] {
  const found = new Map<string, { player: TookOut; times: number }>();
  for (const run of runs) {
    // Traded picks can give two in a round.
    for (const player of run.picks.filter((p) => p.round === round)) {
      const seen = found.get(player.playerId);
      found.set(player.playerId, { player, times: (seen?.times ?? 0) + 1 });
    }
  }
  return [...found.values()]
    .sort((a, b) => b.times - a.times || a.player.name.localeCompare(b.player.name))
    .slice(0, SHOWN_PER_ROUND);
}

/** A row for each round. A choice narrows the rounds after it; its own round, and those
 * before, are counted as they were when it was made. */
export function rows(runs: Runs, rounds: number, chosen: readonly Choice[]): readonly Row[] {
  return Array.from({ length: rounds }, (_, i) => {
    const round = i + 1;
    const counted = runs.filter((run) =>
      chosen.filter((c) => c.round < round).every((c) => had(run, c)),
    );
    return { round, of: counted.length, top: topOf(counted, round) };
  });
}

/** The choices after a press on a player: the same one again takes it back; either way the
 * later ones, made among other drafts, are let go. */
export function pressed(chosen: readonly Choice[], choice: Choice): readonly Choice[] {
  const before = chosen.filter((c) => c.round < choice.round);
  const same = chosen.some((c) => c.round === choice.round && c.playerId === choice.playerId);
  return same ? before : [...before, choice];
}

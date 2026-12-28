/**
 * What the page before a league's draft knows of it: its draft date, the person's spot, its
 * size and scoring, read from the league once. What was read is kept as the prep pages keep
 * it ("Your league" and the "Get ready" facts), so the Board, Practice and the cheat sheet
 * open already filled in. A failed read says nothing and keeps nothing.
 */
import type { BoardOut, BoardPlayer, YahooSetupOut } from "../core/api.gen";
import { loadBoard } from "../board/load";
import { readLeague, type KeepersFetch } from "../keepers/load";
import { loadKnownEspn, rememberSeen, setupFromKnown } from "../site/espn-known";
import { sameSource, SLEEPER_USER_KEY } from "../site/league-link";
import {
  boardFormat,
  cleanSetup,
  loadSetup,
  saveSetup,
  setupFromSleeper,
  setupFromYahoo,
  type LeagueSetup,
  type Source,
} from "../site/league-setup";
import { rememberFacts, type Facts } from "../site/ready";
import type { TextStore } from "../dashboard/remembered";
import { pickNumber } from "../site/pick-number";
import { loadYahooSetup, MAX_LEAGUE_NAME, type LeagueFetch } from "./load";

export interface DraftDay {
  readonly setup: LeagueSetup;
  readonly facts: Facts;
  /** The person's ESPN team, named as the Practice page names it. Not kept. */
  readonly team?: string;
  /** The overall numbers of the person's picks in the draft ahead, as Sleeper has them
   * (traded ones counted). Absent: not known. Not kept. */
  readonly myPicks?: readonly number[];
}

export interface DraftDayAsk {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly storage: TextStore;
  readonly now: () => number;
  /** The Sleeper league with the username it was chosen with, or the ESPN or Yahoo league. */
  readonly league:
    | { readonly kind: "sleeper"; readonly id: string; readonly user: string }
    | { readonly kind: "espn" | "yahoo"; readonly id: string };
}

const isSource = (source: Source, league: DraftDayAsk["league"]): boolean =>
  source.kind === league.kind && source.id === league.id;

/** The league's settings into "Your league", unless the person already set them for this
 * league (what was typed stands; the prep pages keep their own watch on changes). Nothing is
 * kept when another league was chosen, or the person signed out, since it was `asked` for. */
function keep(ask: DraftDayAsk, asked: Source, read: Partial<LeagueSetup>, facts: Facts): DraftDay {
  const { storage, league } = ask;
  const was = loadSetup(storage);
  const setup = cleanSetup({ ...was, settingsRead: true, ...read }, was);
  if (!sameSource(was.source, asked)) return { setup, facts };
  // What stands keeps standing; the league's real size and kind are never the person's.
  const stands = isSource(was.source, league) && was.settingsRead;
  const { leagueTeams, formatName } = read;
  saveSetup(storage, stands ? cleanSetup({ leagueTeams, formatName }, was) : setup);
  rememberFacts(storage, `${league.kind}:${league.id}`, facts);
  return { setup, facts };
}

/** Keep what a read of a Yahoo league said; `asked` is "Your league" as it was before. */
export function keepYahooDay(ask: DraftDayAsk, asked: Source, found: YahooSetupOut): DraftDay {
  const { draftDate, drafted } = found.league;
  const teams = found.league.leagueTeams ?? found.league.teams;
  const read = { dateMs: draftDate, readAt: ask.now(), drafted, teams };
  return keep(ask, asked, setupFromYahoo(found, ask.league.id), read);
}

export async function loadDraftDay(ask: DraftDayAsk): Promise<DraftDay | null> {
  const { fetch, serverUrl, token, storage, league } = ask;
  const asked = loadSetup(storage).source;
  const stillChosen = (): boolean => sameSource(loadSetup(storage).source, asked);
  if (league.kind === "sleeper") {
    const answer = await readLeague(
      fetch as KeepersFetch,
      serverUrl,
      token,
      league.id,
      league.user,
      0,
    );
    if (answer.kind !== "ok") return null;
    const { draftDate, drafted } = answer.value.league;
    try {
      if (stillChosen()) storage.setItem(SLEEPER_USER_KEY, league.user);
    } catch {
      // The username is only a convenience for the prep pages.
    }
    const day = keep(ask, asked, setupFromSleeper(answer.value.league, league.id), {
      dateMs: draftDate ?? null, // an answer without one never breaks the page
      readAt: ask.now(),
      drafted,
    });
    const { myPicks } = answer.value.league;
    return myPicks === undefined ? day : { ...day, myPicks };
  }
  if (league.kind === "yahoo") {
    const answer = await loadYahooSetup(fetch, serverUrl, token, league.id);
    return answer.kind === "ok" ? keepYahooDay(ask, asked, answer.setup) : null;
  }
  const known = (await loadKnownEspn(fetch, serverUrl, token)).find(
    (l) => l.leagueId === league.id,
  );
  if (known === undefined || !known.read) return null;
  const day = keep(ask, asked, setupFromKnown(known, loadSetup(storage)), {
    dateMs: known.draftDate,
    readAt: known.readAt,
    drafted: known.drafted,
  });
  if (stillChosen()) rememberSeen(storage, known);
  const team = (known.yourTeam ?? "").trim().slice(0, MAX_LEAGUE_NAME);
  return team === "" ? day : { ...day, team };
}

/** How many players the page shows (a phone shows the first four). */
export const SHOWN = 6;

/** Who usually goes around pick `slot`: the first `SHOWN` players whose usual pick is not
 * well before it, earliest first (0, no order yet: who usually goes first). An auction has
 * no usual pick: the most valuable. */
export function aroundPick(board: BoardOut, slot: number | null): readonly BoardPlayer[] {
  if (slot === null) {
    return [...board.players].sort((a, b) => a.valueRank - b.valueRank).slice(0, SHOWN);
  }
  return board.players
    .filter((p) => p.adp !== null && p.adp >= slot - 1)
    .sort((a, b) => (a.adp ?? 0) - (b.adp ?? 0))
    .slice(0, SHOWN);
}

/** The last `BEFORE` players whose usual pick is well before `pick`, earliest first. */
export const BEFORE = 3;
export function justBefore(board: BoardOut, pick: number): readonly BoardPlayer[] {
  return board.players
    .filter((p) => p.adp !== null && p.adp < pick - 1)
    .sort((a, b) => (a.adp ?? 0) - (b.adp ?? 0))
    .slice(-BEFORE);
}

/** The most rounds the card shows. */
export const MOST_ROUNDS = 8;

export interface MyPick {
  readonly round: number;
  readonly pick: number;
}

/** The person's picks in the first rounds: Sleeper's own numbers where it gave them, else
 * worked out from their spot. None without a spot, in an auction or a rookie draft. */
export function myPicks(day: DraftDay): readonly MyPick[] {
  const { setup } = day;
  if (setup.auction || setup.slot === 0 || setup.rookie !== undefined) return [];
  const teams = setup.leagueTeams ?? setup.teams;
  const picks =
    day.myPicks ??
    Array.from({ length: MOST_ROUNDS }, (_, i) =>
      pickNumber(teams, setup.linear === true, i + 1, setup.slot),
    );
  return picks
    .map((pick) => ({ pick, round: Math.ceil(pick / teams) }))
    .filter((one) => one.round <= MOST_ROUNDS);
}

/** Which season the list's numbers are from, when another one's stand in; else `null`. */
export function standInWords(board: BoardOut): string | null {
  if (!board.standsInFor) return null;
  const why = board.unread ? "couldn't be read" : "are out";
  const until = board.unread ? "because" : "until";
  return `By ${board.season ?? "last season's"} projections, ${until} ${board.standsInFor}'s ${why}.`;
}

export interface AroundList {
  readonly board: BoardOut | null;
  readonly players: readonly BoardPlayer[];
  readonly standIn: string | null;
}

export async function loadAroundPick(
  ask: Pick<DraftDayAsk, "fetch" | "serverUrl" | "token">,
  setup: LeagueSetup,
): Promise<AroundList> {
  const board = await loadBoard(ask.fetch, ask.serverUrl, ask.token, boardFormat(setup));
  if (board.kind !== "ok") return { board: null, players: [], standIn: null };
  const players = aroundPick(board.value, setup.auction ? null : setup.slot);
  return { board: board.value, players, standIn: standInWords(board.value) };
}

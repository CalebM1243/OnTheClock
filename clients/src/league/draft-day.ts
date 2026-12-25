/**
 * What the page before a league's draft knows of it: its draft date, the person's spot, its
 * size and scoring, read from the league once. What was read is kept as the prep pages keep
 * it ("Your league" and the "Get ready" facts), so the Board, Practice and the cheat sheet
 * open already filled in. A failed read says nothing and keeps nothing.
 */
import type { BoardOut, BoardPlayer } from "../core/api.gen";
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
  type LeagueSetup,
  type Source,
} from "../site/league-setup";
import { rememberFacts, type Facts } from "../site/ready";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "./load";

export interface DraftDay {
  readonly setup: LeagueSetup;
  readonly facts: Facts;
}

export interface DraftDayAsk {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly storage: TextStore;
  readonly now: () => number;
  /** The Sleeper league with the username it was chosen with, or the ESPN league. */
  readonly league:
    | { readonly kind: "sleeper"; readonly id: string; readonly user: string }
    | { readonly kind: "espn"; readonly id: string };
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
  if (!isSource(was.source, league) || !was.settingsRead) saveSetup(storage, setup);
  rememberFacts(storage, `${league.kind}:${league.id}`, facts);
  return { setup, facts };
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
    return keep(ask, asked, setupFromSleeper(answer.value.league, league.id), {
      dateMs: draftDate ?? null, // an answer without one never breaks the page
      readAt: ask.now(),
      drafted,
    });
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
  return day;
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

export async function loadAroundPick(
  ask: Pick<DraftDayAsk, "fetch" | "serverUrl" | "token">,
  setup: LeagueSetup,
): Promise<readonly BoardPlayer[]> {
  const board = await loadBoard(ask.fetch, ask.serverUrl, ask.token, boardFormat(setup));
  return board.kind === "ok" ? aroundPick(board.value, setup.auction ? null : setup.slot) : [];
}

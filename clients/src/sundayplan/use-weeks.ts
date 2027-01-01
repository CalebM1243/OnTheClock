/** Your leagues, and their lineups read one after another. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { NflGameOut } from "../core/api.gen";
import {
  BUSY_MS,
  KEEP_MS,
  leagueKey,
  loadMyLeagues,
  MAX_READ,
  renewedIn,
  type MyLeague,
  type MyLeagues,
  type YahooAsk,
} from "../league/all-leagues";
import type { LeagueFetch } from "../league/load";
import { readLeague, type Read } from "./load";

export interface Source {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly username: string | null;
  readonly yahoo: YahooAsk;
}

/** The leagues with a week to play, at most {@link MAX_READ}. */
export const playing = (all: readonly MyLeague[]): readonly MyLeague[] =>
  all.filter((l) => !l.over && !l.undrafted && !renewedIn(l, all)).slice(0, MAX_READ);

export function useLeagues(source: Source): MyLeagues | null {
  const { fetch, serverUrl, token, username, yahoo } = source;
  const [mine, setMine] = useState<MyLeagues | null>(null);
  useEffect(() => {
    let live = true;
    setMine(null);
    void loadMyLeagues({ fetch, serverUrl, token }, username, yahoo).then((found) => {
      if (live) setMine(found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, username, yahoo]);
  return mine;
}

/** How often the page checks whether the lineups are due. */
const LOOK_MS = 30_000;

const later = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

/** A lineup already on screen is not lost to a read that failed. */
const kept = (was: Read | undefined, got: Read): Read =>
  got.kind === "lost" && was?.kind === "in" ? was : got;

/** How long before a kickoff the lineups are kept current: inactives come 90 minutes before. */
const BEFORE_MS = 3 * 3_600_000;

/** A game is on or about to start, when a lineup can change at any minute. */
export const moving = (games: readonly NflGameOut[], now: number): boolean =>
  games.some((game) => {
    if (game.state !== "before") return game.state === "on";
    const wait = Date.parse(game.kickoff ?? "") - now;
    return wait > -BEFORE_MS && wait <= BEFORE_MS;
  });

/** What each league adds, by its key, filling in as the answers come. In the hours before a
 * kickoff and while a game is on they are read again every 5 minutes, and when the page is
 * looked at again after longer than that. `again` reads them once more now. */
export function useWeeks(
  source: Source,
  leagues: readonly MyLeague[],
  week: number | null,
  games: readonly NflGameOut[],
  now: () => number,
) {
  const { fetch, serverUrl, token } = source;
  const [reads, setReads] = useState<Readonly<Record<string, Read>>>({});
  const [round, setRound] = useState(0);
  const ids = leagues.map(leagueKey).join(" ");
  useEffect(() => {
    if (week === null) return undefined;
    let here = true;
    const at = { fetch, serverUrl, token };
    const one = async (league: MyLeague): Promise<void> => {
      let got = await readLeague(at, league, week);
      while (here && got.kind === "busy") {
        await later(BUSY_MS);
        if (here) got = await readLeague(at, league, week);
      }
      const key = leagueKey(league);
      if (here) setReads((was) => ({ ...was, [key]: kept(was[key], got) }));
    };
    void (async () => {
      for (const league of leagues) {
        if (!here) return;
        await one(league);
      }
    })();
    return () => {
      here = false;
    };
  }, [fetch, serverUrl, token, ids, week, round]);
  const latest = useRef({ games, now });
  latest.current = { games, now };
  const readAt = useRef(now());
  useEffect(() => {
    readAt.current = latest.current.now();
  }, [ids, week, round]);
  useEffect(() => {
    const look = (): void => {
      const { games: shown, now: clock } = latest.current;
      if (document.visibilityState !== "visible" || !moving(shown, clock())) return;
      if (clock() - readAt.current >= KEEP_MS) setRound((n) => n + 1);
    };
    const timer = setInterval(look, LOOK_MS);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, []);
  return { reads, again: () => setRound((n) => n + 1) };
}

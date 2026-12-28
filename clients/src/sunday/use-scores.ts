/** The one read that serves the page: the lineup answer, as the Lineup tab reads it. */
import { useRef } from "preact/hooks";

import { keptLineup } from "../league/kept";
import { type LiveRead, POLL_MS, useLiveRead } from "../league/keep-current";
import { chosenLeague } from "../league/choice";
import { chosenEspnLeague } from "../league/espn-choice";
import type { LeagueFetch, Platform } from "../league/load";
import { loadLineup, type LoadedLineup } from "../league/lineup-load";
import type { TextStore } from "../dashboard/remembered";
import { pointsOf, sundayPace } from "./scores";

export interface Asking {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly now: () => number;
}

/** The league this browser last looked at, or null where none was chosen. */
export const leagueOf = (storage: TextStore, platform: Platform): string | null =>
  platform === "espn"
    ? chosenEspnLeague(storage)
    : (chosenLeague(storage, platform)?.leagueId ?? null);

export function useScores(asking: Asking): LiveRead<LoadedLineup> {
  const { fetch, serverUrl, token, platform, storage, now } = asking;
  const leagueId = leagueOf(storage, platform);
  const username = chosenLeague(storage, platform)?.username ?? null;
  const moved = useRef({ points: "", at: Number.NEGATIVE_INFINITY });
  return useLiveRead<LoadedLineup>({
    key: leagueId === null ? null : [platform, leagueId, username ?? ""].join("\u0000"),
    read: () => loadLineup(fetch, serverUrl, token, platform, leagueId ?? "", username),
    now,
    replaces: (answer) => answer.kind !== "problem" || answer.gone === true,
    pace: (shown) => {
      if (shown.kind !== "ok") return null;
      const points = pointsOf(shown.lineup);
      if (points !== moved.current.points) moved.current = { points, at: now() };
      return sundayPace(shown.lineup, platform, now(), moved.current.at);
    },
    kept: leagueId === null ? null : keptLineup({ storage, token, platform, leagueId, username }),
    keptWillDo: (_, age) => age < POLL_MS / 10,
    pull: false,
  });
}

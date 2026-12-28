/** The two Boards the page compares, each asked for and tried again by itself. */
import { useEffect, useState } from "preact/hooks";

import type { BoardOut, LeagueFormat } from "../core/api.gen";
import { loadBoard, boardPath, type BoardFetch, type Format, type Result } from "../board/load";
import { readLeague, type KeepersFetch } from "../keepers/load";
import type { TextStore } from "../dashboard/remembered";

const SLEEPER_USER = "ontheclock.keepers.sleeperUser.v1";

export interface Asking {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BoardFetch;
}

export function useBoard(
  from: Asking,
  format: Format | null,
): { readonly read: Result<BoardOut> | null; readonly again: () => void } {
  const [found, setFound] = useState<{ key: string; read: Result<BoardOut> } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = format === null ? "" : `${boardPath(format)} ${from.token} ${attempt}`;
  useEffect(() => {
    if (format === null) return undefined;
    let live = true;
    void loadBoard(from.fetch, from.serverUrl, from.token, format).then((read) => {
      if (live) setFound({ key, read });
    });
    return () => {
      live = false;
    };
  }, [from.fetch, from.serverUrl, key]);
  return {
    read: found !== null && found.key === key ? found.read : null,
    again: () => setAttempt((n) => n + 1),
  };
}

/** The scoring rules of a Sleeper league the Board doesn't count; none when not known. */
export function useLeftOut(
  from: Asking & { readonly storage: TextStore },
  leagueId: string | null,
): LeagueFormat["scoringLeftOut"] {
  const [found, setFound] = useState<{ id: string; left: LeagueFormat["scoringLeftOut"] } | null>(
    null,
  );
  useEffect(() => {
    let user = "";
    try {
      user = from.storage.getItem(SLEEPER_USER) ?? "";
    } catch {
      // Blocked storage: the list is left out.
    }
    if (leagueId === null || user === "") return undefined;
    let live = true;
    void readLeague(from.fetch as KeepersFetch, from.serverUrl, from.token, leagueId, user, 0).then(
      (read) => {
        if (live && read.kind === "ok") {
          setFound({ id: leagueId, left: read.value.league.scoringLeftOut ?? [] });
        }
      },
    );
    return () => {
      live = false;
    };
  }, [from.fetch, from.serverUrl, from.token, leagueId]);
  return found !== null && found.id === leagueId ? found.left : [];
}

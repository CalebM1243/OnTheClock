/** Who each team plays next: read from the newest week's recap when a team is first opened. */
import { useEffect, useRef, useState } from "preact/hooks";

import { type NextGame, nextGames } from "./season-games";
import { loadStory } from "./story-load";
import type { RosterAsking } from "./TeamRoster";

const NONE: ReadonlyMap<number, NextGame> = new Map();

export interface NextGames {
  readonly games: ReadonlyMap<number, NextGame>;
  /** Asks once; an answer that is no recap leaves the games out. */
  readonly ask: () => void;
}

export function useNextGames(asking: RosterAsking | undefined): NextGames {
  const [games, setGames] = useState(NONE);
  const asked = useRef(false);
  const live = useRef(true);
  useEffect(() => () => void (live.current = false), []);
  // Another league starts over.
  useEffect(() => {
    asked.current = false;
    setGames(NONE);
  }, [asking?.platform, asking?.leagueId]);
  const ask = (): void => {
    if (asking === undefined || asked.current) return;
    asked.current = true;
    const { fetch, serverUrl, token, platform, leagueId } = asking;
    void loadStory(fetch, serverUrl, token, platform, leagueId, null, asking.username ?? "").then(
      (got) => {
        if (live.current && got.kind === "ok") setGames(nextGames(got.story));
      },
    );
  };
  return { games, ask };
}

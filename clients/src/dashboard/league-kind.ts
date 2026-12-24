/**
 * Which kind of league this browser has chosen, for the Draft page: so the page can lead with
 * the Sleeper draft box for a Sleeper league, and stop offering the extension to a person
 * whose ESPN league was already read. The code that knows (the saved setup and what was read)
 * loads after the page is up, as for the "Get ready" line, so the page is no heavier.
 */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "./remembered";

/** `null` until known, and for a league that was only typed or none at all. */
export type LeagueKind = { readonly platform: "sleeper" | "espn"; readonly read: boolean } | null;

/** True once the saved setup has been looked at and holds no league. */
export function noLeagueYet(answer: {
  readonly answered: boolean;
  readonly kind: LeagueKind;
}): boolean {
  return answer.answered && answer.kind === null;
}

export function useLeagueKind(storage: TextStore): LeagueKind {
  return useLeagueAnswer(storage).kind;
}

/** What is known of the chosen league: `answered` turns true once the saved setup has
 * been looked at, so "none" can be told from "not looked at yet". */
export function useLeagueAnswer(storage: TextStore): {
  readonly answered: boolean;
  readonly kind: LeagueKind;
} {
  const [answer, setAnswer] = useState<{ answered: boolean; kind: LeagueKind }>({
    answered: false,
    kind: null,
  });
  useEffect(() => {
    let live = true;
    void Promise.all([import("../site/league-setup"), import("../site/ready")]).then(
      ([setup, ready]) => {
        if (!live) return;
        const { source } = setup.loadSetup(storage);
        const key = ready.leagueKey(source);
        if (key === null || (source.kind !== "sleeper" && source.kind !== "espn")) {
          setAnswer({ answered: true, kind: null });
          return;
        }
        const read = ready.loadReady(storage).facts[key] !== undefined;
        setAnswer({ answered: true, kind: { platform: source.kind, read } });
      },
      () => undefined,
    ); // a chunk that can't load: the page stays as it was
    return () => {
      live = false;
    };
  }, [storage]);
  return answer;
}

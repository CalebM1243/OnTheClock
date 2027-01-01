/**
 * Which ESPN league a tab reads (issue #1002). Every ESPN tab first asks the server for the
 * list of leagues. A lost, cut-off or slow answer is a failure, not an empty list: it must
 * never be read as "your last visit is over a week old" or "no league yet".
 */
import { useEffect, useState } from "preact/hooks";

import { ESPN_CHOICE_KEY, rememberEspnLeagues, type Failure, type LeagueFetch } from "./load";
import { loadListedEspn } from "./espn-listed";

/** What the list of ESPN leagues came to. `none` is a good answer with no league in it. */
export type EspnChoice =
  | { readonly kind: "looking" }
  | { readonly kind: "league"; readonly leagueId: string }
  | { readonly kind: "none" }
  | { readonly kind: "failed"; readonly failure: Failure; readonly retry: () => void };

/** The league this browser chose before, when it is a plausible ESPN league number. */
export function chosenEspnLeague(store: { getItem(key: string): string | null }): string | null {
  const kept = store.getItem(ESPN_CHOICE_KEY);
  return kept !== null && /^\d{1,12}$/.test(kept) ? kept : null;
}

/** Keeps the league a tab opens by itself. Once its read expires the list is empty, and the
 * button to open it on ESPN still needs its number. */
export function keepOpenedEspnLeague(
  store: { getItem(key: string): string | null; setItem(key: string, value: string): void },
  leagueId: string,
): void {
  if (chosenEspnLeague(store) !== null) return;
  try {
    store.setItem(ESPN_CHOICE_KEY, leagueId);
  } catch {
    // A full or blocked store only loses the number.
  }
}

export function useEspnChoice(props: {
  readonly serverUrl: string;
  readonly storage: {
    getItem(key: string): string | null;
    setItem(key: string, value: string): void;
  };
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: string;
}): EspnChoice {
  const { serverUrl, storage, fetch, token, platform } = props;
  // A league this browser already chose is asked for at once, beside the list (issue #1008).
  const [choice, setChoice] = useState<EspnChoice>(() => {
    const kept = platform === "espn" ? chosenEspnLeague(storage) : null;
    return kept === null ? { kind: "looking" } : { kind: "league", leagueId: kept };
  });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadListedEspn(fetch, serverUrl, token, {
      shown: chosenEspnLeague(storage),
      quick: true,
    }).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      const kept = chosenEspnLeague(storage);
      if (result.kind !== "ok") {
        // The list is only missing: a league this browser already chose is still the league.
        const retry = (): void => {
          setChoice({ kind: "looking" });
          setAttempt((n) => n + 1);
        };
        setChoice(
          kept !== null && result.kind === "problem"
            ? { kind: "league", leagueId: kept }
            : { kind: "failed", failure: result, retry },
        );
        return;
      }
      const league = result.leagues.find((k) => k.leagueId === kept) ?? result.leagues[0];
      if (league !== undefined) keepOpenedEspnLeague(storage, league.leagueId);
      setChoice(
        league === undefined ? { kind: "none" } : { kind: "league", leagueId: league.leagueId },
      );
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage, attempt]);
  return platform === "espn" ? choice : { kind: "none" };
}

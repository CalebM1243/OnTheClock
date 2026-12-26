/**
 * Whether the rewind page is worth linking to: the pages of the How it did group ask the
 * server which seasons can be replayed and leave "Your past draft" out of their row of
 * links when there are none. The link waits for the answer: it is the last one, so it may
 * come without moving the others, but it never shows and then goes. Any answer but a clear
 * "none" (a failed one, a key still to enter) shows it, so a hiccup never hides the page.
 */
import { useEffect, useState } from "preact/hooks";

import { loadSeasons, type LoadedSeasons, type RewindFetch } from "./load";

/** The server's list of ready seasons, or null until it has answered. */
export function useSeasons(
  fetchFn: RewindFetch,
  serverUrl: string,
  token: string,
): LoadedSeasons | null {
  const [seasons, setSeasons] = useState<LoadedSeasons | null>(null);
  useEffect(() => {
    let live = true;
    setSeasons(null);
    void loadSeasons(fetchFn, serverUrl, token).then((result) => {
      if (live) setSeasons(result);
    });
    return () => {
      live = false;
    };
  }, [fetchFn, serverUrl, token]);
  return seasons;
}

/** True only when the server clearly says there are no seasons. */
export const noSeasons = (seasons: LoadedSeasons | null): boolean =>
  seasons?.kind === "ok" && seasons.seasons.length === 0;

export function useRewindLinked(fetchFn: RewindFetch, serverUrl: string, token: string): boolean {
  const seasons = useSeasons(fetchFn, serverUrl, token);
  return seasons !== null && !noSeasons(seasons);
}

/** The milestones page's frame: reads the numbers, again every minute while games are on,
 * then the chosen league's roster. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Milestones } from "../core/api.gen";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { loadMilestones, type ListFetch } from "./load";
import { MilestonesPage } from "./MilestonesPage";
import { loadYours } from "./yours";
import type { Yours } from "./yours-key";
import { useHold } from "../ui/hold";

/** Between reads while a game is on. */
export const LIVE_MS = 60_000;

export function MilestonesApp(props: {
  readonly serverUrl: string;
  readonly fetch: ListFetch & LeagueFetch;
  readonly storage: TextStore;
}): JSX.Element {
  const { serverUrl, fetch, storage } = props;
  const [found, setFound] = useState<Milestones | null>(null);
  const [missing, setMissing] = useState(false);
  /** `undefined` while the league is read. */
  const [yours, setYours] = useState<Yours | null | undefined>(undefined);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async (): Promise<void> => {
      const answer = document.hidden
        ? undefined
        : await loadMilestones(fetch, serverUrl, undefined, loadRemembered(storage).token);
      if (!live) return;
      if (answer) setFound(answer);
      else if (answer === null) setMissing(true);
      // A failed read keeps the numbers already shown, and is asked again.
      if (answer === undefined || answer === null || answer.live) {
        timer = setTimeout(() => void read(), LIVE_MS);
      }
    };
    void read();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [fetch, serverUrl, storage, attempt]);
  useEffect(() => {
    let live = true;
    void loadYours(storage, fetch, serverUrl)
      .then((read) => {
        if (live) setYours(read);
      })
      .catch(() => {
        if (live) setYours(null);
      });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage]);
  const again = (): void => {
    setMissing(false);
    setAttempt((n) => n + 1);
  };
  const hold = useHold(found !== null, yours !== undefined);
  return (
    <MilestonesPage
      found={hold ? null : found}
      missing={missing}
      yours={yours ?? null}
      onRetry={again}
    />
  );
}

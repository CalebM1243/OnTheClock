/**
 * The Steady page (issue #2229): how often each player has given a good week so far.
 * Read-only, counts only; it says nothing about next week.
 */
import type { JSX } from "preact";
import { PlayerOpener } from "../player/Tap";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { loadSetupWithLeague, sleeperUserOf } from "../site/league-link";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { loadSteady, POSITIONS, type Loaded, type Position, type SteadyFetch } from "./load";
import { SteadyList } from "./SteadyPage";

export const HEADING = "Steady or up and down";
const LINE = "How often each player has given a good week so far.";

export interface SteadyAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: SteadyFetch;
}

function useList(props: SteadyAppProps, token: string, position: Position, attempt: number) {
  const { serverUrl, storage, fetch } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const setup = loadSetupWithLeague(storage);
    const user = sleeperUserOf(storage) ?? "";
    void loadSteady(fetch, serverUrl, token, setup, user, position).then((found) => {
      if (live) setLoaded(found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, position, attempt]);
  return loaded;
}

function Body(props: {
  loaded: Loaded | null;
  onKey: (key: string) => void;
  onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null)
    return (
      <p class="ots-card" role="status">
        Counting games…
      </p>
    );
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "problem")
    return (
      <div class="ots-card" role="alert">
        <p>{loaded.message}</p>
        <button type="button" class="ot-btn" onClick={props.onRetry}>
          Try again
        </button>
      </div>
    );
  return (
    <>
      {!loaded.league && (
        <p class="ostd-key">
          {loaded.unread ? (
            "Your league can't be read right now, so this lists every player."
          ) : (
            <a href="/app/league/">Open your league to see your own players</a>
          )}
        </p>
      )}
      <SteadyList list={loaded.list} />
    </>
  );
}

export function SteadyApp(props: SteadyAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [position, setPosition] = useState<Position>("RB");
  const [attempt, setAttempt] = useState(0);
  const loaded = useList(props, token, position, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={null} title={HEADING} line={LINE} />
        <SignInRanOut />
        <div class="ot-seg ostd-positions" role="group" aria-label="Position">
          {POSITIONS.map((one) => (
            <button
              key={one}
              type="button"
              aria-pressed={one === position}
              onClick={() => setPosition(one)}
            >
              {one}
            </button>
          ))}
        </div>
        <Body loaded={loaded} onKey={useKey} onRetry={() => setAttempt((n) => n + 1)} />
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

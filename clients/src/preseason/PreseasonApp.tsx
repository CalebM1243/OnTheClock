/**
 * "Preseason" (issue #2710): who played with the starters in August and who got the ball.
 * Read-only, and no advice: no number here reaches a ranking or a pick.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener } from "../player/Tap";
import { PageHeader } from "../site/PageHeader";
import { OUR_SIDE, Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { Games } from "./Games";
import { loadPreseason, type LoadedPreseason } from "./load";
import { useListed } from "./mine";
import { Loading } from "../league/Loading";

export interface PreseasonProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export const WARNING =
  "Starters often sit out. A long evening can mean a player is fighting for a job.";

/** Outside this summer's games the title says which summer's these are. */
const headingOf = (loaded: LoadedPreseason | null): string =>
  loaded?.kind === "ok" && !loaded.games.current ? `Preseason ${loaded.games.season}` : "Preseason";

export function PreseasonApp(props: PreseasonProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedPreseason | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPreseason(fetch, serverUrl, token).then((answer) => {
      if (live) setLoaded(answer);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  const listed = useListed(fetch, serverUrl, token);
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="preseason" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading={headingOf(loaded)}
        help="preseason"
        line="Who played with the starters, and who got the ball."
      />
      {loaded === null && <Loading shape="rows">Reading the preseason games…</Loading>}
      {loaded?.kind === "ok" && loaded.games.lines.length === 0 && (
        <p class="ots-status">No preseason games have been played yet.</p>
      )}
      {loaded?.kind === "ok" && loaded.games.lines.length > 0 && (
        <PlayerOpener platform="sleeper">
          <p class="otpre-warning">{WARNING}</p>
          <Games games={loaded.games} listed={listed} />
        </PlayerOpener>
      )}
      {loaded !== null && loaded.kind !== "ok" && (
        <Problem
          page
          what="the preseason"
          message={"message" in loaded ? loaded.message : OUR_SIDE}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      <SiteFooter from="preseason" />
    </div>
  );
}

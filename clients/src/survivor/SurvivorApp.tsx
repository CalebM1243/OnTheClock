/** The survivor pool page (`/app/survivor/`): every club's chance to win every week, the
 * clubs you have used, and the best plan for the weeks left. Your picks stay on the
 * device. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { Board } from "./Board";
import { loadChances, type Loaded } from "./load";

export interface SurvivorAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

function Season(
  props: SurvivorAppProps & {
    readonly token: string;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const { fetch, serverUrl, token } = props;
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadChances(fetch, serverUrl, token).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  if (loaded === null) return <Loading shape="card">Working out the chances…</Loading>;
  if (loaded.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="the chances"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  const { data } = loaded;
  if (data.status === "waiting") {
    return <p class="ots-card onv-card">This opens with the {data.season} schedule in May.</p>;
  }
  return (
    <>
      <h2 class="onv-year" data-page-heading>
        {data.season} season
      </h2>
      {data.status === "over" && (
        <p class="ots-card onv-card">
          This season is over. The next one opens with the {data.season + 1} schedule in May.
        </p>
      )}
      <Board data={data} storage={props.storage} />
    </>
  );
}

export function SurvivorApp(props: SurvivorAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="survivor" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page="survivor"
        heading="Survivor pool"
        line="Use each club once: where the good weeks are."
      />
      <Season {...props} token={token} onLock={setLocked} />
      <SiteFooter />
    </div>
  );
}

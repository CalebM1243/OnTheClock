/** /app/playoff-pool/ (#2221): who will score most over the whole NFL playoffs. */
import { useEffect, useState } from "preact/hooks";
import type { JSX } from "preact";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { loadPool, SCORINGS, type LoadedPool, type PoolFetch, type Scoring } from "./load";
import { PoolView } from "./PoolView";
import { WAITING } from "./words";

export interface PoolProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: PoolFetch;
}

function Body(props: {
  readonly loaded: LoadedPool | null;
  readonly storage: TextStore;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { loaded } = props;
  if (loaded === null) return <Loading>Playing out the playoffs…</Loading>;
  if (loaded.kind === "needs-key") return null;
  if (loaded.kind === "problem")
    return (
      <Problem page what="the playoff pool" message={loaded.message} onRetry={props.onRetry} />
    );
  if (loaded.pool.status === "waiting") return <Empty heading="Not set yet">{WAITING}</Empty>;
  return <PoolView pool={loaded.pool} storage={props.storage} />;
}

export function PoolApp({ serverUrl, storage, fetch }: PoolProps): JSX.Element {
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [scoring, setScoring] = useState<Scoring>("ppr");
  const [loaded, setLoaded] = useState<LoadedPool | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPool(fetch, serverUrl, token, scoring).then((read) => {
      if (live) setLoaded(read);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, scoring, round]);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setRound((n) => n + 1);
  };
  const needsKey = loaded?.kind === "needs-key";
  if (useSignedOut(token, needsKey))
    return <SignInPage page="playoff-pool" wrongKey={needsKey && loaded.wrongKey} onKey={useKey} />;
  return (
    <div class="ots-frame">
      <PageHeader page="playoff-pool" line="Who will score most over the whole NFL playoffs." />
      <div class="ot-seg pp-seg" role="group" aria-label="Scoring">
        {SCORINGS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === scoring}
            onClick={() => setScoring(value)}
          >
            {label}
          </button>
        ))}
      </div>
      <Body loaded={loaded} storage={storage} onRetry={() => setRound((n) => n + 1)} />
      <a class="pp-bracket" href="/app/nfl-playoffs/">
        See the playoff bracket and scores.
      </a>
      <SiteFooter />
    </div>
  );
}

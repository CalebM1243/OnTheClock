/**
 * The stats page's frame: loads the numbers, asks for the access key when the server
 * wants one, then shows the page. The key is the dashboard's own (same origin, same
 * stored settings), so a person who has used the dashboard here is not asked again.
 */
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadStats, type Loaded, type StatsFetch } from "./load";
import { StatsPage } from "./StatsPage";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { useRewindLinked } from "../rewind/ready";
import { SignInPage } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";

export interface StatsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: StatsFetch;
}

export function StatsApp(props: StatsAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const rewindLinked = useRewindLinked(fetch, serverUrl, token);

  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadStats(fetch, serverUrl, token).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };

  if (loaded?.kind === "needs-key")
    return (
      <SignInPage page="stats" current="/app/stats/" wrongKey={loaded.wrongKey} onKey={useKey} />
    );

  return (
    <div class="ots-frame">
      <PageHeader
        page="stats"
        line="What the advice would have done in past drafts, and how that was measured."
        hide={rewindLinked ? [] : ["rewind"]}
      />
      <Body loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
      <p>
        <a class="ot-btn" href="../record/">
          Lineup record
        </a>
      </p>
      <SiteFooter current="/app/stats/" />
    </div>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Loading the numbers…</Loading>;
  if (loaded.kind === "ok") return <StatsPage board={loaded.board} />;
  if (loaded.kind === "needs-key") return <></>; // the whole page is the sign-in screen
  return <Problem page what="the results" message={loaded.message} onRetry={props.onRetry} />;
}

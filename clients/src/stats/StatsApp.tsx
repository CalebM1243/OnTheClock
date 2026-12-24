/**
 * The stats page's frame: loads the numbers, asks for the access key when the server
 * wants one, then shows the page. The key is the dashboard's own (same origin, same
 * stored settings), so a person who has used the dashboard here is not asked again.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadStats, type Loaded, type StatsFetch } from "./load";
import { StatsPage } from "./StatsPage";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { useRewindLinked } from "../rewind/ready";
import { KeyForm } from "../site/KeyForm";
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

  return (
    <div class="ots-frame">
      <PageHeader
        page="stats"
        line="What the advice would have done in past drafts, and how that was measured."
        hide={rewindLinked ? [] : ["rewind"]}
      />
      <Body loaded={loaded} onKey={useKey} onRetry={() => setAttempt((n) => n + 1)} />
      <SiteFooter />
    </div>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Loading the numbers…</Loading>;
  if (loaded.kind === "ok") return <StatsPage board={loaded.board} />;
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {loaded.message}
      </p>
      <button type="button" onClick={props.onRetry}>
        Try again
      </button>
    </div>
  );
}

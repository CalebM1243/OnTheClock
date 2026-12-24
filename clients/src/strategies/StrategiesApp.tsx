/**
 * The strategies page's frame: loads the data, asks for the access key when the
 * server wants one (the dashboard's own key, as on the stats page), then shows it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Strategies } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { KeyForm } from "../site/KeyForm";
import type { Loaded, StatsFetch } from "../stats/load";
import { loadStrategies } from "./load";
import { StrategiesPage } from "./StrategiesPage";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { useRewindLinked } from "../rewind/ready";
import { SiteFooter } from "../ui/SiteNav";

export interface StrategiesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: StatsFetch;
}

export function StrategiesApp(props: StrategiesAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<Loaded<Strategies> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const rewindLinked = useRewindLinked(fetch, serverUrl, token);

  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadStrategies(fetch, serverUrl, token).then((result) => {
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
        page="strategies"
        heading="Draft strategies"
        line="Well-known plans, tested against the advice."
        hide={rewindLinked ? [] : ["rewind"]}
      />
      <Body loaded={loaded} onKey={useKey} onRetry={() => setAttempt((n) => n + 1)} />
      <SiteFooter />
    </div>
  );
}

function Body(props: {
  readonly loaded: Loaded<Strategies> | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Loading the strategies…</Loading>;
  if (loaded.kind === "ok") return <StrategiesPage page={loaded.board} />;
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

/**
 * The strategies page's frame: loads the data, asks for the access key when the
 * server wants one (the dashboard's own key, as on the stats page), then shows it.
 */
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Strategies } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { SignInPage } from "../site/SignInGate";
import type { Loaded, StatsFetch } from "../stats/load";
import { loadStrategies } from "./load";
import { StrategiesPage } from "./StrategiesPage";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { useRewindLinked } from "../rewind/ready";
import { AuctionLine } from "../site/AuctionLine";
import { SiteFooter } from "../ui/SiteNav";

export interface StrategiesAppProps {
  /** The data the built page was drawn from (`draw.tsx`): shown at once, not fetched. */
  readonly drawn?: Strategies | null;
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: StatsFetch;
}

export function StrategiesApp(props: StrategiesAppProps): JSX.Element {
  const { serverUrl, storage, fetch, drawn = null } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<Loaded<Strategies> | null>(() =>
    drawn === null ? null : { kind: "ok", board: drawn },
  );
  const [attempt, setAttempt] = useState(0);
  const rewindLinked = useRewindLinked(fetch, serverUrl, token);

  useEffect(() => {
    if (drawn !== null) return;
    let live = true;
    setLoaded(null);
    void loadStrategies(fetch, serverUrl, token).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt, drawn]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };

  if (loaded?.kind === "needs-key") {
    const { wrongKey } = loaded;
    return (
      <SignInPage page="strategies" current="/app/strategies/" wrongKey={wrongKey} onKey={useKey} />
    );
  }

  return (
    <div class="ots-frame">
      <PageHeader
        page="strategies"
        heading="Which draft strategies work?"
        line="Against our draft advice, not an average manager."
        hide={rewindLinked ? [] : ["rewind"]}
      />
      <AuctionLine storage={storage} />
      <Body loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
      <SiteFooter current="/app/strategies/" from="strategies" />
    </div>
  );
}

function Body(props: {
  readonly loaded: Exclude<Loaded<Strategies>, { kind: "needs-key" }> | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Loading the strategies…</Loading>;
  if (loaded.kind === "ok") return <StrategiesPage page={loaded.board} />;
  return <Problem page what="the strategies" message={loaded.message} onRetry={props.onRetry} />;
}

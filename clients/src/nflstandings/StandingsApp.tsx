/** The NFL standings page (`/app/standings/`, issue #2210). With a league chosen, the clubs
 * your players are on have a dot. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { loadTradeLeague } from "../league/trade-load";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { loadStandings, type LoadedStandings } from "./load";
import { myClubs } from "./mine";
import { StandingsView } from "./StandingsView";

export interface StandingsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const NONE: ReadonlySet<string> = new Set();

function useStandings(props: StandingsAppProps, token: string, attempt: number) {
  const { fetch, serverUrl } = props;
  const [loaded, setLoaded] = useState<LoadedStandings | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadStandings(fetch, serverUrl, token).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  return loaded;
}

/** Your players' clubs; none with no league chosen or while it can't be read. */
function useMine(props: StandingsAppProps, token: string, setup: LeagueSetup) {
  const { fetch, serverUrl, storage } = props;
  const { source } = setup;
  const platform = source.kind === "typed" ? null : source.kind;
  const leagueId = source.kind === "typed" ? null : source.id;
  const [mine, setMine] = useState(NONE);
  useEffect(() => {
    setMine(NONE);
    if (platform === null || leagueId === null) return;
    let live = true;
    const choice = loadChoice(storage);
    const username = choice?.leagueId === leagueId ? choice.username : null;
    void loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username).then((got) => {
      if (live && got.kind === "ok") setMine(myClubs(got.league));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, platform, leagueId]);
  return mine;
}

function Season(
  props: StandingsAppProps & {
    readonly token: string;
    readonly setup: LeagueSetup;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const [attempt, setAttempt] = useState(0);
  const loaded = useStandings(props, props.token, attempt);
  const mine = useMine(props, props.token, props.setup);
  if (loaded === null) return <Loading shape="card">Reading the standings…</Loading>;
  if (loaded.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="the standings"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return <StandingsView standings={loaded.standings} mine={mine} />;
}

export function StandingsApp(props: StandingsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="standings" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page="standings" heading="Standings" line="The NFL's eight divisions." />
      <LeagueBar
        setup={setup}
        onChange={setSetup}
        storage={storage}
        serverUrl={props.serverUrl}
        token={token}
        fetch={props.fetch}
      />
      <Season {...props} token={token} setup={setup} onLock={setLocked} />
      <SiteFooter />
    </div>
  );
}

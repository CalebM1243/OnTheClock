/** The NFL standings page (`/app/standings/`, issue #2210). With a league chosen (on the
 * League page or a draft prep page), the clubs your players are on have a dot. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { loadTradeLeague } from "../league/trade-load";
import { LeagueLine } from "../site/LeagueLine";
import { loadSetupWithLeague } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { KeptLine, useKept } from "../site/use-kept";
import { loadStandings, wholeStandings } from "./load";
import { myClubs } from "./mine";
import { StandingsView } from "./StandingsView";

export interface StandingsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const NONE: ReadonlySet<string> = new Set();

function useStandings(props: StandingsAppProps, token: string, attempt: number) {
  const { fetch, serverUrl, storage } = props;
  return useKept({
    storage,
    token,
    what: "standings",
    check: wholeStandings,
    read: async () => {
      const got = await loadStandings(fetch, serverUrl, token);
      return got.kind === "ok" ? { kind: "ok" as const, value: got.standings } : got;
    },
    again: [fetch, serverUrl, token, attempt],
  });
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
  return (
    <>
      <KeptLine shown={loaded} what="the standings" onRetry={() => setAttempt((n) => n + 1)} />
      <StandingsView standings={loaded.value} mine={mine} />
    </>
  );
}

export function StandingsApp(props: StandingsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  // Read again after signing in: the account may bring a league with it.
  const setup = useMemo(() => loadSetupWithLeague(storage), [storage, token]);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="standings" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page="standings" back heading="Standings" line="The NFL's eight divisions." />
      <LeagueLine storage={props.storage} />
      <Season {...props} token={token} setup={setup} onLock={setLocked} />
      <SiteFooter />
    </div>
  );
}

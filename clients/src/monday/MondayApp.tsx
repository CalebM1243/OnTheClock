/**
 * "Monday mock" (issue #3045), at `/app/monday/`: the person's league drafted by the server
 * once a week with the same luck, so what differs from last Monday is the players' news.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { PlayerOpener } from "../player/Tap";
import type { Client } from "../practice/load";
import { LeagueBar } from "../site/LeagueBar";
import { sourceIsDynasty } from "../site/league-kind";
import { loadSetupWithLeague } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { namedLeague } from "../site/named-league";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { leagueKey } from "../site/ready";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { leagueOf, type League } from "./load";
import { Mock } from "./Mock";
import { notFor } from "./model";
import { Start } from "./Start";
import { STILL_WAITING, useMonday } from "./use-monday";

export interface MondayProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: Client["fetch"];
}

const LINE = "Your league, drafted once a week with the newest rankings.";

export function MondayApp(props: MondayProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setSetup(loadSetupWithLeague(storage));
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="monday" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  const why = notFor(setup, sourceIsDynasty(storage, setup.source));
  const league = leagueOf(setup.source);
  return (
    <div class="ots-frame">
      <PlayerOpener
        platform="sleeper"
        serverUrl={serverUrl}
        storage={storage}
        token={token}
        fetch={fetch}
      >
        <PageHeader page={null} help="monday" heading="Monday mock" line={LINE} />
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={serverUrl}
          token={token}
          fetch={fetch}
        />
        {league === null || why !== "" ? (
          <p class="ots-card">{why}</p>
        ) : (
          <Page
            key={leagueKey(setup.source)}
            client={{ fetch, baseUrl: serverUrl, token }}
            league={league}
            name={namedLeague(setup.source, storage)}
            setup={setup}
            storage={storage}
            onLocked={() => setLocked(true)}
          />
        )}
        <SiteFooter from="monday" />
      </PlayerOpener>
    </div>
  );
}

interface PageProps {
  readonly client: Client;
  readonly league: League;
  readonly name: string;
  readonly setup: LeagueSetup;
  readonly storage: TextStore;
  readonly onLocked: () => void;
}

function Page(props: PageProps): JSX.Element {
  const { client, league } = props;
  const read = useMonday(client, league);
  const { got, failed } = read;
  useEffect(() => {
    if (failed?.status === 401) props.onLocked();
  }, [failed]);
  if (failed !== null) {
    return <Problem page what="your Monday mock" message={failed.message} onRetry={read.again} />;
  }
  if (got === null) return <Loading shape="card">Loading your Monday mock…</Loading>;
  if (got.state === "off") return <Start {...props} onStarted={read.set} />;
  return (
    <>
      <Doing state={got.state} message={got.message} first={got.draft === null} read={read} />
      {got.draft !== null && (
        <Mock
          client={client}
          league={league}
          name={props.name}
          got={got}
          draft={got.draft}
          onWeek={read.week}
        />
      )}
      <Stop client={client} league={league} onStopped={read.again} remove={read.remove} />
    </>
  );
}

/** What the server is doing, when it isn't simply done. */
function Doing(props: {
  readonly state: string;
  readonly message: string | null;
  readonly first: boolean;
  readonly read: ReturnType<typeof useMonday>;
}): JSX.Element | null {
  const { state, first, read } = props;
  if (state === "ended") {
    return (
      <p class="ots-card">Your league has drafted, so this is the last mock from before it.</p>
    );
  }
  if (state === "failed") {
    return (
      <p class="ots-card" role="status">
        We couldn't draft your league this week. {props.message} We try again every hour.
      </p>
    );
  }
  if (state === "ready") return null;
  if (read.stopped) {
    return (
      <p class="ots-card omo-actions" role="status">
        <span>{STILL_WAITING}</span>
        <button type="button" class="ot-btn" onClick={read.again}>
          Look again
        </button>
      </p>
    );
  }
  const words = first ? "Drafting your league…" : "Drafting this week's mock…";
  return (
    <Loading shape={first ? "card" : "none"} timed>
      {`${words} It takes a minute or two, longer while someone drafts for real.`}
    </Loading>
  );
}

/** Switching it off, which deletes the weeks kept: asked once more. */
function Stop(props: {
  readonly client: Client;
  readonly league: League;
  readonly onStopped: () => void;
  readonly remove: () => Promise<string>;
}): JSX.Element {
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const stop = (): void => {
    setBusy(true);
    void props.remove().then((problem) => {
      setBusy(false);
      if (problem === "") props.onStopped();
      else setSaid(problem);
    });
  };
  if (!asking) {
    return (
      <p class="omo-actions">
        <button type="button" class="ot-btn" onClick={() => setAsking(true)}>
          Stop the Monday mock
        </button>
      </p>
    );
  }
  return (
    <section class="ots-card" role="group" aria-labelledby="omo-stop">
      <p id="omo-stop">
        <strong>Stop and delete every week?</strong> You can't get them back.
      </p>
      <p class="omo-actions">
        <button type="button" class="ot-btn" disabled={busy} onClick={stop}>
          Yes, delete them
        </button>
        <button type="button" class="ot-btn" disabled={busy} onClick={() => setAsking(false)}>
          Keep it
        </button>
      </p>
      <p role="status">{said}</p>
    </section>
  );
}

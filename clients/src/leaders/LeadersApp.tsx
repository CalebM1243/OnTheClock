/** The best of the week (`/app/leaders/`): the best team anyone could have started, then the
 * leaders at each position. With a league chosen it uses the league's scoring and lineup
 * spots and says whose each player is. `#week-5` names a week, `#season` the season. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { PlayerOpener } from "../player/Tap";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague, sleeperUserOf } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { ShareButton } from "../share/ShareButton";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { cardData } from "./card";
import { LeadersView } from "./LeadersView";
import { leaguePath, loadLeaders, type Asked, type Loaded, type Week } from "./load";
import { heading, weekFromHash, weekHash } from "./words";
import { SCORES_LATER } from "../league/before-start";
import { Note } from "../league/Note";

/** The address after the `#`, and a way to hear it change. */
export interface Hash {
  readonly read: () => string;
  readonly watch: (changed: () => void) => () => void;
}

export interface LeadersAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly hash: Hash;
}

function useWeek(hash: Hash): Week {
  const [week, setWeek] = useState(() => weekFromHash(hash.read()));
  useEffect(() => hash.watch(() => setWeek(weekFromHash(hash.read()))), [hash]);
  return week;
}

function useLeaders(props: LeadersAppProps, token: string, asked: Asked, attempt: number) {
  const { fetch, serverUrl } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const { week, scoring, user } = asked;
  const kind = asked.source.kind;
  const id = asked.source.kind === "typed" ? "" : asked.source.id;
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadLeaders(fetch, serverUrl, token, asked).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, week, scoring, user, kind, id, attempt]);
  return loaded;
}

/** The week before and after, and the season. Links, so Back goes back a week. */
function Weeks(props: { readonly week: number; readonly latest: number }): JSX.Element {
  const { week, latest } = props;
  const link = (to: number, words: string): JSX.Element => (
    <a class="ot-btn" href={weekHash(to)}>
      {words}
    </a>
  );
  if (week === 0) return <>{latest > 0 && link(latest, "Back to the week")}</>;
  return (
    <>
      {week > 1 && link(week - 1, "Week before")}
      {week < latest && link(week + 1, "Week after")}
      {link(0, "Season so far")}
    </>
  );
}

function Shown(props: {
  readonly loaded: Extract<Loaded, { kind: "ok" }>;
  readonly asked: Asked;
}): JSX.Element {
  const { leaders, note } = props.loaded;
  const mine = note === null && leaguePath(props.asked) !== null;
  const empty = leaders.positions.every(({ players }) => players.length === 0);
  return (
    <>
      <div class="onl-weeks">
        <h2 data-page-heading>{heading(leaders)}</h2>
        <Weeks week={leaders.week} latest={leaders.latest} />
        {!leaders.soFar && !empty && (
          <ShareButton
            load={() => import("./ShareSheet").then((m) => m.LeadersSheet)}
            sheet={{ data: cardData(leaders, mine ? null : props.asked.scoring) }}
          />
        )}
      </div>
      {note !== null && <Note words={note} />}
      {leaders.soFar && (
        <p role="status">So far: games are still on. The picture can be shared once they end.</p>
      )}
      {empty ? (
        // Said once: before the season the note already says why nothing is here.
        note !== SCORES_LATER && <p class="ots-card onl-card">No games have been played yet.</p>
      ) : (
        <LeadersView leaders={leaders} />
      )}
    </>
  );
}

function Board(
  props: LeadersAppProps & {
    readonly token: string;
    readonly setup: LeagueSetup;
    readonly week: Week;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const [attempt, setAttempt] = useState(0);
  const { source, scoring } = props.setup;
  const user = source.kind === "sleeper" ? sleeperUserOf(props.storage) : null;
  const asked: Asked = { week: props.week, scoring, source, user };
  const loaded = useLeaders(props, props.token, asked, attempt);
  if (loaded === null) return <Loading shape="card">Reading the week's scores…</Loading>;
  if (loaded.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="the week's scores"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return <Shown loaded={loaded} asked={asked} />;
}

export function LeadersApp(props: LeadersAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const week = useWeek(props.hash);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="leaders" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener
        platform="sleeper"
        serverUrl={props.serverUrl}
        storage={storage}
        token={token}
        fetch={props.fetch}
      >
        <PicturesFrom platform="sleeper">
          <PageHeader
            page="leaders"
            heading="Best of the week"
            line="The best team anyone could have started, and the leaders."
          />
          <LeagueBar
            setup={setup}
            onChange={setSetup}
            storage={storage}
            serverUrl={props.serverUrl}
            token={token}
            fetch={props.fetch}
          />
          <Board {...props} token={token} setup={setup} week={week} onLock={setLocked} />
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

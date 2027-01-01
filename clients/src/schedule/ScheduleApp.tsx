/** The NFL schedule page (`/app/schedule/`): every club's season on one page. With a league
 * chosen, your players are named under their club. `#team/LAR` names a club, which a phone
 * opens by itself. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { ESPN_404, loadChoice, type LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { loadTradeLeague, type LoadedTradeLeague } from "../league/trade-load";
import { PlayerOpener } from "../player/Tap";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { clubFromHash, type Club } from "../teams/clubs";
import type { Hash } from "../teams/TeamsApp";
import { KeptLine, useKept } from "../site/use-kept";
import { loadSchedule, wholeSchedule } from "./load";
import { mineByClub, type Mine } from "./mine";
import { ScheduleView } from "./ScheduleView";
import { PLAYERS_LATER, saysClosed } from "../league/before-start";
import { Note } from "../league/Note";

export interface ScheduleAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly hash: Hash;
}

function useClub(hash: Hash): Club | null {
  const [club, setClub] = useState(() => clubFromHash(hash.read()));
  useEffect(() => hash.watch(() => setClub(clubFromHash(hash.read()))), [hash]);
  return club;
}

function useSeason(props: ScheduleAppProps, token: string, attempt: number) {
  const { fetch, serverUrl, storage } = props;
  return useKept({
    storage,
    token,
    what: "schedule",
    check: wholeSchedule,
    read: async () => {
      const got = await loadSchedule(fetch, serverUrl, token);
      return got.kind === "ok" ? { kind: "ok" as const, value: got.schedule } : got;
    },
    again: [fetch, serverUrl, token, attempt],
  });
}

/** Your players by club; `null` with no league chosen or while it can't be read. */
function useMine(props: ScheduleAppProps, token: string, setup: LeagueSetup) {
  const { fetch, serverUrl, storage } = props;
  const { source } = setup;
  const platform = source.kind === "typed" ? null : source.kind;
  const leagueId = source.kind === "typed" ? null : source.id;
  const [loaded, setLoaded] = useState<LoadedTradeLeague | null>(null);
  useEffect(() => {
    setLoaded(null);
    if (platform === null || leagueId === null) return;
    let live = true;
    const choice = loadChoice(storage);
    const username = choice?.leagueId === leagueId ? choice.username : null;
    void loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, platform, leagueId]);
  const mine = useMemo<Mine | null>(
    () => (loaded?.kind === "ok" ? mineByClub(loaded.league) : null),
    [loaded],
  );
  // A finished league has no players to name, which is no fault (issue #2500).
  const failed = loaded?.kind === "problem" ? loaded.message : null;
  // Before the season there is nothing to read: said as it is, not as a failure.
  const early = loaded?.kind === "problem" && loaded.waiting === true;
  const asItIs = failed === null || early || failed === ESPN_404;
  const said = early && saysClosed(failed ?? "") ? PLAYERS_LATER : failed;
  const problem = asItIs ? said : `Your players couldn't be read: ${failed}`;
  const reading = platform !== null && loaded === null;
  return { mine, problem, reading };
}

function Season(
  props: ScheduleAppProps & {
    readonly club: Club | null;
    readonly token: string;
    readonly setup: LeagueSetup;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const [attempt, setAttempt] = useState(0);
  const loaded = useSeason(props, props.token, attempt);
  const { mine, problem, reading } = useMine(props, props.token, props.setup);
  if (loaded === null) return <Loading shape="card">Reading the schedule…</Loading>;
  if (loaded.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="the schedule"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  const { season, clubs } = loaded.value;
  if (clubs.length === 0) {
    return <p class="ots-card ons-card">The {season} schedule comes out in May.</p>;
  }
  return (
    <>
      <h2 class="ons-year">{season} NFL schedule</h2>
      <KeptLine shown={loaded} what="the schedule" onRetry={() => setAttempt((n) => n + 1)} />
      {problem !== null && <Note words={problem} />}
      <ScheduleView
        schedule={loaded.value}
        club={props.club}
        mine={mine}
        reading={reading}
        source={props.setup.source.kind === "espn" ? "espn" : "sleeper"}
      />
    </>
  );
}

export function ScheduleApp(props: ScheduleAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const club = useClub(props.hash);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="schedule" wrongKey={locked === true} onKey={useKey} />;
  }
  const platform = setup.source.kind === "typed" ? "sleeper" : setup.source.kind;
  return (
    <div class="ots-frame">
      <PlayerOpener
        platform={platform}
        serverUrl={props.serverUrl}
        storage={storage}
        token={token}
        fetch={props.fetch}
      >
        <PageHeader
          page="schedule"
          back
          heading="Schedule"
          line="Every club's opponents, byes and weeks 15 to 17."
        />
        <LeagueBar
          chip
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
        />
        <Season {...props} club={club} token={token} setup={setup} onLock={setLocked} />
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

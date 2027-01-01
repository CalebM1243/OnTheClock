/** The NFL teams page: every club, then one club's depth chart (`#team/LAR`). With a league
 * chosen each row also says who has the player, from the rosters Trades reads. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch, type Platform } from "../league/load";
import { Loading } from "../league/Loading";
import { loadTradeLeague, type LoadedTradeLeague } from "../league/trade-load";
import { PlayerOpener } from "../player/Tap";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { FindPlayer } from "../site/FindPlayer";
import { PageHeader } from "../site/PageHeader";
import { useKept } from "../site/use-kept";
import { loadSchedule, wholeSchedule } from "../schedule/load";
import { mineByClub } from "../schedule/mine";
import { weekLines } from "../schedule/week-lines";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { clubFromHash, isFreeWork, type Club } from "./clubs";
import { FreeWork } from "./FreeWork";
import { GivenUp, useAllowed } from "./GivenUp";
import { loadTeam, type LoadedTeam } from "./load";
import { ownersOf } from "./owners";
import { TeamList, type Yours } from "./TeamList";
import { ClubHeader, TeamPage, type Rosters } from "./TeamPage";

export interface Hash {
  readonly read: () => string;
  readonly watch: (changed: () => void) => () => void;
}

export interface TeamsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly hash: Hash;
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

/** A club's page, the table of free work, or (both `null`/false) the list of clubs. */
function useView(hash: Hash): { readonly club: Club | null; readonly free: boolean } {
  const read = (): { club: Club | null; free: boolean } => {
    const at = hash.read();
    return { club: clubFromHash(at), free: isFreeWork(at) };
  };
  const [view, setView] = useState(read);
  useEffect(() => hash.watch(() => setView(read())), [hash]);
  return view;
}

/** The two views of all the clubs. */
function Views(props: { readonly free: boolean }): JSX.Element {
  return (
    <nav class="ont-views" aria-label="Views">
      <a href="#" aria-current={props.free ? undefined : "page"}>
        Depth charts
      </a>
      <a href="#free" aria-current={props.free ? "page" : undefined}>
        Free work
      </a>
    </nav>
  );
}

/** One club, read again when it (or the key) changes. */
function useTeam(props: TeamsAppProps, token: string, code: string, attempt: number) {
  const { fetch, serverUrl } = props;
  const [loaded, setLoaded] = useState<{ code: string; team: LoadedTeam } | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTeam(fetch, serverUrl, token, code).then((team) => {
      if (live) setLoaded({ code, team });
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, code, attempt]);
  // The read of the club before is not this one's.
  return loaded?.code === code ? loaded.team : null;
}

/** The chosen league's rosters; `undefined` with no league chosen. */
function useLeague(
  props: TeamsAppProps,
  token: string,
  setup: LeagueSetup,
): LoadedTradeLeague | null | undefined {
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
  return platform === null ? undefined : loaded;
}

function rostersOf(
  loaded: LoadedTradeLeague | null | undefined,
  platform: Platform | null,
): Rosters | null {
  if (loaded?.kind !== "ok" || platform === null) return null;
  const owners = ownersOf(loaded.league, platform);
  return {
    owner: owners.of,
    defense: owners.defense,
    // ESPN's view is asked by ESPN's number; a player without one is told here.
    ask: (player) =>
      platform !== "espn" ? player.playerId : player.espnId === null ? null : String(player.espnId),
  };
}

/** The list of clubs: names at once, then this week's games and your players' clubs. */
function Clubs(
  props: TeamsAppProps & { readonly token: string; readonly setup: LeagueSetup },
): JSX.Element {
  const { fetch, serverUrl, storage, token, setup } = props;
  const schedule = useKept({
    storage,
    token,
    what: "schedule",
    check: wholeSchedule,
    read: async () => {
      const got = await loadSchedule(fetch, serverUrl, token);
      return got.kind === "ok" ? { kind: "ok" as const, value: got.schedule } : got;
    },
    again: [fetch, serverUrl, token],
  });
  const league = useLeague(props, token, setup);
  const platform = setup.source.kind === "typed" ? null : setup.source.kind;
  const mine = useMemo(() => (league?.kind === "ok" ? mineByClub(league.league) : null), [league]);
  const lines = useMemo(
    () => weekLines(schedule?.kind === "ok" ? schedule.value : null),
    [schedule],
  );
  const yours: Yours =
    league === null
      ? "reading"
      : mine === null
        ? null
        : { by: mine, source: platform ?? "sleeper" };
  return <TeamList lines={lines} yours={yours} />;
}

function ClubView(
  props: TeamsAppProps & {
    readonly club: Club;
    readonly token: string;
    readonly setup: LeagueSetup;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const { club, setup } = props;
  const [attempt, setAttempt] = useState(0);
  const loaded = useTeam(props, props.token, club.code, attempt);
  const league = useLeague(props, props.token, setup);
  const platform = setup.source.kind === "typed" ? null : setup.source.kind;
  const leagueId = setup.source.kind === "typed" ? null : setup.source.id;
  const given = useAllowed(props.fetch, props.serverUrl, props.token, platform, leagueId);
  const rosters = useMemo(() => rostersOf(league, platform), [league, platform]);
  if (loaded?.kind === "needs-key") {
    return <Locked wrongKey={loaded.wrongKey} onLock={props.onLock} />;
  }
  return (
    <>
      <ClubHeader club={club} />
      {loaded === null ? (
        <Loading shape="card">Reading the depth chart…</Loading>
      ) : loaded.kind === "problem" ? (
        <Problem
          page
          what={`the ${club.name}`}
          message={loaded.message}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      ) : (
        <TeamPage
          club={club}
          team={loaded.team}
          rosters={rosters}
          rostersProblem={
            league?.kind === "problem" || league?.kind === "over" ? league.message : null
          }
          now={(props.now ?? Date.now)()}
        />
      )}
      <GivenUp team={club.code} found={given} />
    </>
  );
}

export function TeamsApp(props: TeamsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const { club, free } = useView(props.hash);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="teams" wrongKey={locked === true} onKey={useKey} />;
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
          page="teams"
          under={<FindPlayer />}
          // A club's own page has "All teams".
          back={club === null}
          heading="Depth charts"
          line="This week's games. Tap a team for who is hurt and next up."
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
        {club === null ? (
          <>
            <Views free={free} />
            {free ? (
              <FreeWork {...props} token={token} onLock={setLocked} />
            ) : (
              <Clubs {...props} token={token} setup={setup} />
            )}
          </>
        ) : (
          <ClubView {...props} club={club} token={token} setup={setup} onLock={setLocked} />
        )}
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

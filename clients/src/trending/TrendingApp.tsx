/**
 * Trending (issue #2199): whom everybody adds and drops on Sleeper today, and whether he is
 * free in your leagues. Facts only; whether to add him is the player view's to say, in the
 * league picked here.
 */
import type { JSX } from "preact";
import { oneOf, useKept } from "../site/keep-choice";
import { KeptLine, useLast } from "../site/use-kept";
import { useEffect, useState } from "preact/hooks";

import type { TrendingLeague, TrendingOut, TrendingPlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadMyLeagues, type MyLeague } from "../league/all-leagues";
import {
  chosenLeague,
  ESPN_CHOICE_KEY,
  loadPlatform,
  saveChoice,
  savePlatform,
  type Failure,
  type LeagueFetch,
} from "../league/load";
import { myUsername } from "../league/league-count";
import { Loading } from "../league/Loading";
import { PlayerOpener, Tap, TapName, type TapPlayer } from "../player/Tap";
import { FindPlayer } from "../site/FindPlayer";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { StatusTag } from "../ui/StatusTag";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadFree, loadTrending, MAX_ASKED, type Server } from "./load";

export interface TrendingAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
type Which = "added" | "dropped";
const AT_POSITION = oneOf<string>("", ...POSITIONS);

/** The leagues of the two sites this page can answer for, over ones left out. */
function useLeagues(at: Server, storage: TextStore): readonly MyLeague[] {
  const [leagues, setLeagues] = useState<readonly MyLeague[]>([]);
  const { fetch, serverUrl, token } = at;
  useEffect(() => {
    let live = true;
    void loadMyLeagues({ fetch, serverUrl, token }, myUsername(storage)).then((found) => {
      if (!live) return;
      const playing = found.leagues.filter(
        (one) => one.platform !== "yahoo" && !one.over && !one.undrafted,
      );
      setLeagues(playing.slice(0, MAX_ASKED));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage]);
  return leagues;
}

function useFree(at: Server, leagues: readonly MyLeague[]): readonly TrendingLeague[] {
  const [free, setFree] = useState<readonly TrendingLeague[]>([]);
  const { fetch, serverUrl, token } = at;
  useEffect(() => {
    let live = true;
    const asked = leagues.map((one) => ({
      platform: one.platform as "sleeper" | "espn",
      leagueId: one.leagueId,
    }));
    void loadFree({ fetch, serverUrl, token }, asked).then((got) => {
      if (live) setFree(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagues]);
  return free;
}

/** The league the site has open: the one a player's view speaks of. */
function openLeague(storage: TextStore, leagues: readonly MyLeague[]): MyLeague | undefined {
  const platform = loadPlatform(storage);
  const id =
    platform === "espn"
      ? storage.getItem(ESPN_CHOICE_KEY)
      : (chosenLeague(storage, platform)?.leagueId ?? null);
  return leagues.find((one) => one.platform === platform && one.leagueId === id) ?? leagues[0];
}

/** Picking a league here picks it for the whole site, as its own switcher does. */
function pickLeague(storage: TextStore, league: MyLeague): void {
  savePlatform(storage, league.platform);
  if (league.platform === "espn") storage.setItem(ESPN_CHOICE_KEY, league.leagueId);
  else saveChoice(storage, { leagueId: league.leagueId, username: league.username ?? "" });
}

/** "Free in 2 of your 3 leagues", of those that could be read; nothing when none could. */
export function freeWords(playerId: string, leagues: readonly TrendingLeague[]): string | null {
  const known = leagues.filter((one) => one.known);
  if (known.length === 0) return null;
  const free = known.filter((one) => one.free.includes(playerId)).length;
  if (known.length === 1) return free === 1 ? "Free in your league" : null;
  return free === 0 ? null : `Free in ${free} of your ${known.length} leagues`;
}

function Row(props: {
  readonly player: TrendingPlayer;
  readonly most: number;
  readonly which: Which;
  /** His id in the league picked, else Sleeper's, which the view can find him by. */
  readonly opens: Pick<TapPlayer, "playerId" | "bySleeperId">;
  readonly free: string | null;
}): JSX.Element {
  const { player, free } = props;
  const game = [player.team, player.opponent].filter(Boolean).join(" · ");
  const share = Math.round((100 * player.count) / Math.max(1, props.most));
  const tapped: TapPlayer = {
    ...props.opens,
    name: player.name,
    position: player.position,
    team: player.team,
    injury: player.injury,
  };
  return (
    <li class="ott-row ot-taps">
      <Tap
        // His id at Sleeper, where the picture comes from: the view's may be ESPN's.
        pic={<PlayerPic source="sleeper" player={player} />}
        player={tapped}
      />
      <span class="ott-words">
        <span class="ott-name">
          <strong class="ot-keep">
            <TapName player={tapped} />
          </strong>{" "}
          {player.injury !== null && <StatusTag status={player.injury} />}
        </span>
        <span class="ott-facts">
          {player.position !== null && (
            <span class="op-pos" data-pos={player.position}>
              {player.position}
            </span>
          )}{" "}
          {game}
        </span>
        {player.fact !== null && <span class="ott-fact">{player.fact}</span>}
        {free !== null && <span class="ott-free">{free}</span>}
      </span>
      <span class="ott-count">
        <span>{player.count.toLocaleString("en-US")}</span>
        <span class="ot-sr">{props.which === "added" ? " adds" : " drops"}</span>
        <span class="ott-bar" aria-hidden="true">
          <span style={{ width: `${share}%` }} />
        </span>
      </span>
    </li>
  );
}

function Choices(props: {
  readonly which: Which;
  readonly onWhich: (which: Which) => void;
  readonly position: string;
  readonly onPosition: (position: string) => void;
}): JSX.Element {
  return (
    <div class="ott-choices">
      <div class="ot-seg" role="group" aria-label="Adds or drops">
        {(["added", "dropped"] as const).map((one) => (
          <button
            key={one}
            type="button"
            aria-pressed={props.which === one}
            onClick={() => props.onWhich(one)}
          >
            {one === "added" ? "Added" : "Dropped"}
          </button>
        ))}
      </div>
      <label class="ott-pick">
        Position
        <select value={props.position} onChange={(e) => props.onPosition(e.currentTarget.value)}>
          <option value="">All</option>
          {POSITIONS.map((one) => (
            <option key={one} value={one}>
              {one}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function LeaguePick(props: {
  readonly leagues: readonly MyLeague[];
  readonly picked: MyLeague;
  readonly onPick: (league: MyLeague) => void;
}): JSX.Element {
  const key = (one: MyLeague): string => `${one.platform}:${one.leagueId}`;
  return (
    <label class="ott-pick">
      Open players in
      <select
        value={key(props.picked)}
        onChange={(e) => {
          const next = props.leagues.find((one) => key(one) === e.currentTarget.value);
          if (next !== undefined) props.onPick(next);
        }}
      >
        {props.leagues.map((one) => (
          <option key={key(one)} value={key(one)}>
            {one.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function Listed(props: {
  readonly lists: TrendingOut;
  readonly which: Which;
  readonly position: string;
  readonly free: readonly TrendingLeague[];
  readonly picked: MyLeague | undefined;
}): JSX.Element {
  const { lists, which, position, picked } = props;
  const all = lists[which];
  const shown = position === "" ? all : all.filter((one) => one.position === position);
  const answer = props.free.find(
    (one) => one.platform === picked?.platform && one.leagueId === picked.leagueId,
  );
  // ESPN numbers its players its own way: one the league doesn't list opens by Sleeper's.
  const opens = (id: string): Pick<TapPlayer, "playerId" | "bySleeperId"> => {
    const espns = picked?.platform === "espn" ? answer?.ids[id] : undefined;
    return espns === undefined ? { playerId: id, bySleeperId: true } : { playerId: espns };
  };
  if (shown.length === 0) return <p class="ott-none">Nobody at this position right now.</p>;
  return (
    <ol class="ott-list">
      {shown.map((player) => (
        <Row
          key={player.playerId}
          player={player}
          most={all[0]?.count ?? 1}
          which={which}
          opens={opens(player.playerId)}
          free={freeWords(player.playerId, props.free)}
        />
      ))}
    </ol>
  );
}

function Trending(props: {
  readonly at: Server;
  readonly storage: TextStore;
  readonly lists: TrendingOut;
}): JSX.Element {
  const { at, storage, lists } = props;
  const [which, setWhich] = useKept<Which>("trending.which", oneOf("added", "dropped"), "added");
  const [position, setPosition] = useKept<string>("trending.position", AT_POSITION, "");
  const [, setRound] = useState(0);
  const leagues = useLeagues(at, storage);
  const free = useFree(at, leagues);
  const picked = openLeague(storage, leagues);
  const body = (
    <section class="ots-card ott-card">
      <Choices which={which} onWhich={setWhich} position={position} onPosition={setPosition} />
      {picked !== undefined && leagues.length > 1 && (
        <LeaguePick
          leagues={leagues}
          picked={picked}
          onPick={(league) => {
            pickLeague(storage, league);
            setRound((n) => n + 1);
          }}
        />
      )}
      <Listed lists={lists} which={which} position={position} free={free} picked={picked} />
      <p class="ott-credit">Adds and drops on Sleeper, last {lists.hours} hours.</p>
      {lists.week === null && (
        <p class="ott-credit">
          In the off-season the lists are short, and many are adds in dynasty leagues.
        </p>
      )}
    </section>
  );
  // With no league, his season alone.
  if (picked === undefined) return <PlayerOpener platform="sleeper">{body}</PlayerOpener>;
  return (
    <PlayerOpener
      key={`${picked.platform}:${picked.leagueId}`}
      platform={picked.platform}
      storage={storage}
      fetch={at.fetch}
      serverUrl={at.serverUrl}
      token={at.token}
    >
      {body}
    </PlayerOpener>
  );
}

export function TrendingApp(props: TrendingAppProps): JSX.Element {
  const { fetch, serverUrl, storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "trending",
    read: () => loadTrending({ fetch, serverUrl, token }),
    again: [fetch, serverUrl, attempt],
  });
  const refused: Failure | null = loaded !== null && loaded.kind !== "ok" ? loaded : null;
  const signedOut = useSignedOut(token, refused?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = refused?.kind === "needs-key" && refused.wrongKey;
    return <SignInPage page="trending" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page="trending"
        under={<FindPlayer />}
        heading="Trending"
        line="Whom everybody is adding and dropping today."
      />
      {loaded === null && <Loading shape="card">Reading today's adds and drops…</Loading>}
      {refused !== null && refused.kind !== "needs-key" && (
        <Problem
          page
          what="today's adds and drops"
          message={refused.message}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      <KeptLine
        shown={kept}
        what="today's adds and drops"
        onRetry={() => setAttempt((n) => n + 1)}
      />
      {loaded?.kind === "ok" && (
        <Trending at={{ fetch, serverUrl, token }} storage={storage} lists={loaded.lists} />
      )}
      <SiteFooter />
    </div>
  );
}

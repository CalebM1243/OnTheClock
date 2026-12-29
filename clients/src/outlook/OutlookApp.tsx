/**
 * "Game weather" (issue #2145): each of the week's games with its roof, rain, temperature
 * and both clubs' expected points, in order of kickoff or with the highest-scoring clubs on
 * top. With a league chosen, your starters stand under their game. Read-only.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LineupPlayerOut, OutlookGame, OutlookOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { LeagueLine } from "../site/LeagueLine";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { ClubLink } from "../site/ClubLink";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { ClubLogo } from "../teams/ClubLogo";
import { SiteFooter } from "../ui/SiteNav";
import { loadOutlook, type LoadedOutlook } from "./load";
import { useStarters } from "./mine";
import { ageWords, byKickoff, clubsByPoints, kickoffWords, roofWords, skyWords } from "./words";

export interface OutlookProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now?: () => number;
}

type View = "kickoff" | "points";

const rainCounts = new Set(["QB", "RB", "WR", "TE"]);

function Starters(props: {
  readonly game: OutlookGame;
  readonly players: readonly LineupPlayerOut[];
}): JSX.Element | null {
  const { game, players } = props;
  if (players.length === 0) return null;
  const counted = game.counted && players.some((p) => rainCounts.has(p.position ?? ""));
  return (
    <>
      <p class="oto-yours">Yours: {players.map((p) => shortName(p.name, p.position)).join(", ")}</p>
      {counted && <p class="oto-counted">Counted in your lineup</p>}
    </>
  );
}

function Game(props: {
  readonly game: OutlookGame;
  readonly mine: readonly LineupPlayerOut[];
}): JSX.Element {
  const { game } = props;
  const sky = skyWords(game);
  const place = [game.stadium, game.city, roofWords(game)].filter((p) => p !== "" && p !== null);
  const here = props.mine.filter((p) => p.team === game.away || p.team === game.home);
  return (
    <li class="ots-card">
      <h3>
        <ClubLink code={game.away}>
          <ClubLogo code={game.away} />
          {game.away}
        </ClubLink>{" "}
        at{" "}
        <ClubLink code={game.home}>
          <ClubLogo code={game.home} />
          {game.home}
        </ClubLink>
      </h3>
      <p class="oto-when">{kickoffWords(game.kickoff)}</p>
      <p class="oto-place">{place.join(" · ")}</p>
      {sky !== "" && (
        <p class="oto-sky" data-rain={game.rain}>
          {game.rain && <span aria-hidden="true">💧 </span>}
          {sky}
        </p>
      )}
      {game.awayPoints !== null && game.homePoints !== null && (
        <p class="oto-points">
          Expected points: {game.away} <b>{game.awayPoints}</b>, {game.home}{" "}
          <b>{game.homePoints}</b>
        </p>
      )}
      <Starters game={game} players={here} />
    </li>
  );
}

function ByPoints(props: { readonly games: readonly OutlookGame[] }): JSX.Element {
  const clubs = clubsByPoints(props.games);
  if (clubs.length === 0) return <p class="ots-status">No game has its figures yet.</p>;
  return (
    <ol class="ots-card oto-clubs">
      {clubs.map((club) => (
        <li key={club.team}>
          <span>
            <ClubLink code={club.team}>
              <ClubLogo code={club.team} />
              <b>{club.team}</b>
            </ClubLink>{" "}
            <small>{club.against}</small>
          </span>
          <b>{club.points}</b>
        </li>
      ))}
    </ol>
  );
}

function Week(props: {
  readonly outlook: OutlookOut;
  readonly mine: readonly LineupPlayerOut[];
  readonly now: number;
}): JSX.Element {
  const { outlook } = props;
  const [view, setView] = useState<View>("kickoff");
  if (outlook.week === null) return <p class="ots-status">The regular season is over.</p>;
  const button = (one: View, text: string): JSX.Element => (
    <button type="button" aria-pressed={view === one} onClick={() => setView(one)}>
      {text}
    </button>
  );
  const rained = outlook.games.some((g) => g.sky === "ready");
  return (
    <section class="oto" aria-labelledby="oto-week">
      <h2 id="oto-week" data-page-heading>
        Week {outlook.week}
      </h2>
      <div class="ot-seg oto-views" role="group" aria-label="Order by">
        {button("kickoff", "By kickoff")}
        {button("points", "Most expected points")}
      </div>
      {view === "kickoff" ? (
        <ul class="oto-games">
          {byKickoff(outlook.games).map((game) => (
            <Game key={game.home} game={game} mine={props.mine} />
          ))}
        </ul>
      ) : (
        <ByPoints games={outlook.games} />
      )}
      <p class="oto-note">
        Expected points come from each game's total and margin in the schedule file
        {outlook.linesReadAt !== null && `, read ${ageWords(outlook.linesReadAt, props.now)}`}.
      </p>
      <p class="oto-note">
        {rained && "Weather: NOAA's HRRR forecast, rain over the game's four hours. "}A forecast
        reaches two days ahead at most.
      </p>
    </section>
  );
}

export function OutlookApp(props: OutlookProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedOutlook | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadOutlook(fetch, serverUrl, token).then((answer) => {
      if (live) setLoaded(answer);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  const week = loaded?.kind === "ok" ? loaded.outlook.week : null;
  const mine = useStarters(fetch, serverUrl, token, storage, week);
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="outlook" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        back
        heading="Game weather"
        help="outlook"
        line="Rain, temperature and the points each club is expected to score."
      />
      <LeagueLine storage={props.storage} />
      {loaded === null && (
        <p class="oto-wait" role="status">
          Reading this week's games…
        </p>
      )}
      {loaded?.kind === "ok" && (
        <Week outlook={loaded.outlook} mine={mine} now={(props.now ?? Date.now)()} />
      )}
      {loaded !== null && loaded.kind !== "ok" && (
        <Problem
          page
          what="game weather"
          message={"message" in loaded ? loaded.message : "Try again in a few minutes."}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      <SiteFooter from="outlook" />
    </div>
  );
}

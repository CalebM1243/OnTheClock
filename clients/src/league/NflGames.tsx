/**
 * "NFL games" (issue #2035): every game of the week with its score and channel, and my
 * starters and my opponent's in each. Under More. The scores have no league in them; the
 * players are those of the lineup answers This week already reads.
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupPlayerOut, NflGameOut, NflGamesOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { driveOf } from "./goal-line";
import { Tap, TapName } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { ProblemRow } from "../site/Problem";
import { logoUrl } from "../ui/PlayerPic";
import { loadBoth, type LoadedBoth } from "./both-load";
import { Freshness, useLiveRead } from "./keep-current";
import { Loading } from "./Loading";
import { chosenLeague } from "./load";
import { meta } from "./more-meta";
import { NeedsKey } from "./NeedsKey";
import { useChosenLeague } from "./Moves";
import { loadNflGames, type LoadedNfl } from "./nfl-load";
import { onGameWish, takeGameWish, type GameAsked } from "./game-wish";
import { NflGameSheet } from "./NflGame";
import { inGame, NOBODY, sidesOf, type Sides } from "./nfl-mine";
import { askAgainIn, grouped, stateWords, winnerOf } from "./nfl-words";
import { PicturesFrom } from "./pics";
import type { LeagueTab, TabProps } from "./types";
import { useWeekLineup } from "./use-week-lineup";

/** Whose players are where. Nothing while no league is chosen or its answers aren't here:
 * the games stand without them. */
function useSides(props: TabProps, week: number | null): { sides: Sides; leagueId: string } {
  const chosen = useChosenLeague(props);
  const leagueId = typeof chosen === "string" ? chosen : "";
  const { fetch, serverUrl, token, platform, storage, now } = props;
  const username = chosenLeague(storage, platform)?.username ?? undefined;
  const asking = { fetch, serverUrl, token, platform, leagueId, username, onKey: props.onKey };
  const read = useWeekLineup(asking, props, leagueId !== "");
  const lineup = read.loaded?.kind === "ok" ? read.loaded.lineup : null;
  const paired = lineup !== null && lineup.opponent !== null && !lineup.survive;
  const both = useLiveRead<LoadedBoth>({
    key: paired ? [serverUrl, token, platform, leagueId, "both"].join("\u0000") : null,
    read: () => loadBoth(fetch, serverUrl, token, platform, leagueId, username ?? null),
    now,
    pull: false,
  });
  // Another week's players belong to other games.
  if (lineup === null || lineup.week !== week) return { sides: NOBODY, leagueId };
  const matchup = both.loaded?.kind === "ok" ? both.loaded.both : null;
  return { sides: sidesOf(matchup, lineup), leagueId };
}

/** The game open over the list: the one an address asked for, else the one tapped. */
function useOpenGame() {
  const [open, setOpen] = useState<GameAsked | null>(() => takeGameWish());
  const from = useRef<HTMLElement | null>(null);
  useEffect(
    () =>
      onGameWish(() => {
        const asked = takeGameWish();
        if (asked !== null) setOpen(asked);
      }),
    [],
  );
  const show = (game: GameAsked): void => {
    from.current = document.activeElement as HTMLElement | null;
    setOpen(game);
  };
  return { open, from, show, step: (game: GameAsked) => setOpen(game), shut: () => setOpen(null) };
}

/** The club's logo; its place stays empty where there is none or it doesn't arrive. */
function Logo({ team }: { readonly team: string }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const src = logoUrl(team);
  if (failed || src === "") return <span class="otl-nfl-nologo" aria-hidden="true" />;
  return (
    <img
      alt=""
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      src={src}
    />
  );
}

function Club(props: { readonly game: NflGameOut; readonly side: "away" | "home" }): JSX.Element {
  const { game, side } = props;
  const team = game[side];
  const score = side === "away" ? game.awayScore : game.homeScore;
  const record = side === "away" ? game.awayRecord : game.homeRecord;
  const winner = winnerOf(game);
  return (
    <div class="otl-nfl-club" data-behind={winner !== null && winner !== team}>
      <ClubLink code={team}>
        <Logo team={team} />
      </ClubLink>
      <span class="otl-nfl-name">
        {team} {record !== null && <small>{record}</small>}{" "}
        {side === "home" && <small>at home</small>}{" "}
        {game.ball === team && (
          <span>
            <span aria-hidden="true">● </span>
            <small>has the ball</small>
          </span>
        )}
      </span>{" "}
      {score !== null && <span class="otl-nfl-score">{score}</span>}
    </div>
  );
}

function Men(props: {
  readonly whose: string;
  readonly players: readonly LineupPlayerOut[];
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <div class="otl-nfl-men">
      <span class="otl-nfl-whose" aria-hidden="true">
        {props.whose}
      </span>
      <ul aria-label={`${props.whose}, starting in this game`}>
        {props.players.map((player) => (
          <li
            key={player.playerId}
            class="ot-taps"
            data-drive={driveOf(player.drive)}
            data-theirs={props.whose === "Theirs" || undefined}
          >
            <Tap player={player} />
            <span>{shortName(player.name, player.position)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Game(props: {
  readonly game: NflGameOut;
  readonly scores: boolean;
  readonly sides: Sides;
  readonly onOpen?: ((home: string) => void) | undefined;
}): JSX.Element {
  const { game } = props;
  const here = inGame(props.sides, game.away, game.home);
  const counts = [
    here.mine.length > 0 ? `${here.mine.length} yours` : "",
    here.theirs.length > 0 ? `${here.theirs.length} theirs` : "",
  ].filter((part) => part !== "");
  const state = stateWords(game, props.scores);
  return (
    <li class="ots-card" data-nfl={game.home}>
      <Club game={game} side="away" />
      <Club game={game} side="home" />
      <p class="otl-nfl-state">
        {state}
        {game.redZone && (
          <>
            {state !== "" && " · "}
            <b>Near the goal line</b>
          </>
        )}
      </p>
      {counts.length > 0 && <p class="otl-nfl-count">{counts.join(", ")}</p>}
      <Men whose="Yours" players={here.mine} />
      <Men whose="Theirs" players={here.theirs} />
      {here.bench.length > 0 && (
        <p class="otl-nfl-bench">
          On your bench:{" "}
          {here.bench.map((player, i) => (
            <Fragment key={player.playerId}>
              {i > 0 && ", "}
              <TapName player={player}>{shortName(player.name, player.position)}</TapName>
            </Fragment>
          ))}
        </p>
      )}
      {props.onOpen !== undefined && game.state !== "postponed" && game.state !== "canceled" && (
        <button
          type="button"
          class="ot-next otl-nfl-open"
          onClick={() => props.onOpen?.(game.home)}
        >
          {game.state === "before" ? "Who is expected to start" : "Players and points"}
          <span class="otl-sr">
            {" "}
            in {game.away} at {game.home}
          </span>
          <span aria-hidden="true"> →</span>
        </button>
      )}
    </li>
  );
}

export function NflWeek(props: {
  readonly games: NflGamesOut;
  readonly sides: Sides;
  /** A game was chosen, by its home club. */
  readonly onOpen?: (home: string) => void;
}): JSX.Element {
  const { games, sides } = props;
  if (games.week === null)
    return (
      <p class="ots-status">
        No regular-season games right now. See the <a href="/app/nfl-playoffs/">playoff bracket</a>{" "}
        or the <a href="/app/playoff-pool/">playoff pool</a>.
      </p>
    );
  return (
    <section class="otl-nfl" aria-labelledby="otl-nfl-title">
      <h2 id="otl-nfl-title" data-page-heading>
        Week {games.week}
      </h2>
      <p class="otl-note otl-nfl-go">
        <a class="ot-btn" href="/app/picks/">
          Pick the winners
        </a>
        <a class="otl-nfl-standings" href="/app/standings/">
          NFL standings
        </a>
      </p>
      {!games.scores && <p class="otl-note">Scores aren't available right now.</p>}
      {grouped(games.games).map((group) => (
        <div key={group.head}>
          <h3 class="otl-group">{group.head}</h3>
          <ul class="otl-nfl-list">
            {group.games.map((game) => (
              <Game
                key={game.home}
                game={game}
                scores={games.scores}
                sides={sides}
                onOpen={props.onOpen}
              />
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function Panel(props: TabProps): JSX.Element {
  const { fetch, serverUrl, token, now } = props;
  const read = useLiveRead<LoadedNfl>({
    key: [serverUrl, token].join("\u0000"),
    read: () => loadNflGames(fetch, serverUrl, token),
    now,
    pace: (shown) => (shown.kind === "ok" ? askAgainIn(shown.games.games, now()) : null),
  });
  const answer = read.loaded;
  const shownWeek = answer?.kind === "ok" ? answer.games.week : null;
  const { sides, leagueId } = useSides(props, shownWeek);
  const game = useOpenGame();
  if (answer === null) return <Loading>Reading this week's games…</Loading>;
  if (answer.kind === "needs-key") return <NeedsKey wrongKey={answer.wrongKey} />;
  if (answer.kind !== "ok") {
    const message = "message" in answer ? answer.message : undefined;
    return <ProblemRow part="NFL games" message={message} onRetry={read.refresh} />;
  }
  return (
    <>
      <Freshness read={read} what="newer scores" />
      <NflWeek
        games={answer.games}
        sides={sides}
        onOpen={(home) => {
          if (shownWeek !== null) game.show({ week: shownWeek, home });
        }}
      />
      {game.open !== null && (
        <NflGameSheet
          {...props}
          game={game.open}
          leagueId={leagueId}
          // Another week's game has nobody of this week's matchup in it.
          sides={game.open.week === shownWeek ? sides : NOBODY}
          from={game.from.current}
          onStep={(home) => game.step({ week: game.open?.week ?? 1, home })}
          onClose={game.shut}
        />
      )}
      <p class="otl-note otl-nfl-weather">
        <a href="/app/outlook/">Weather and expected points</a>
      </p>
    </>
  );
}

export const nflTab: LeagueTab = {
  ...meta("nfl"),
  panel: (props) => (
    <PicturesFrom platform={props.platform}>
      <Panel {...props} />
    </PicturesFrom>
  ),
};

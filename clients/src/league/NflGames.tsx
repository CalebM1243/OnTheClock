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
import { Icon } from "../site/Icon";
import { ProblemRow } from "../site/Problem";
import { useHold } from "../ui/hold";
import { logoUrl } from "../ui/PlayerPic";
import { loadBoth, type LoadedBoth } from "./both-load";
import { Freshness, useLiveRead } from "./keep-current";
import { Loading } from "./Loading";
import { livePaceMs } from "./live-pace";
import { chosenLeague } from "./load";
import { meta } from "./more-meta";
import { NeedsKey } from "./NeedsKey";
import { useChosenLeague } from "./Moves";
import { loadNflGames, type LoadedNfl } from "./nfl-load";
import { onGameWish, takeGameWish, type GameAsked } from "./game-wish";
import { NflGameSheet } from "./NflGame";
import { inGame, NOBODY, sidesOf, type Sides } from "./nfl-mine";
import { askAgainIn, grouped, stateParts, winnerOf } from "./nfl-words";
import { PicturesFrom } from "./pics";
import type { LeagueTab, TabProps } from "./types";
import { useWeekLineup } from "./use-week-lineup";

/** Whether whose players are where has come, or never will: nobody's while there is no
 * league, or its lineup couldn't be read. `lineup`: it has answered; `matchup`: it has, or
 * there is none to wait for. */
function sidesSettled(chosen: unknown, lineup: boolean, matchup: boolean): boolean {
  if (chosen === undefined) return false;
  return typeof chosen !== "string" || (lineup && matchup);
}

/** Whose players are where. Nothing while no league is chosen or its answers aren't here:
 * the games stand without them. */
function useSides(
  props: TabProps,
  week: number | null,
): { sides: Sides; leagueId: string; settled: boolean } {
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
    // The points on the cards move as fast as This week's do.
    pace: () => (lineup === null ? null : livePaceMs(lineup, platform, now())),
    pull: false,
  });
  const settled = sidesSettled(chosen, read.loaded !== null, !paired || both.loaded !== null);
  // Another week's players belong to other games.
  if (lineup === null || lineup.week !== week) return { sides: NOBODY, leagueId, settled };
  const matchup = both.loaded?.kind === "ok" ? both.loaded.both : null;
  return { sides: sidesOf(matchup, lineup), leagueId, settled };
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
        <span>
          {team}
          {game.ball === team && (
            <>
              <span class="otl-nfl-ball" aria-hidden="true" />
              <span class="otl-sr"> has the ball</span>
            </>
          )}
        </span>{" "}
        {record !== null && <small>{record}</small>}
      </span>{" "}
      {score !== null && <span class="otl-nfl-score">{score}</span>}
    </div>
  );
}

/** What he has scored once his game is on; before that, what is expected of him. */
function Points(props: { readonly player: LineupPlayerOut }): JSX.Element | null {
  const { scored, projected, unrated } = props.player;
  if (scored !== undefined) return <b>{scored.toFixed(1)}</b>;
  if (unrated === true) return null;
  return <small>{projected.toFixed(1)} proj</small>;
}

/** As many of a side as a line has room for; the game itself lists them all. */
const MOST = 3;

function Men(props: {
  readonly whose: string;
  readonly players: readonly LineupPlayerOut[];
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  const more = props.players.length - MOST;
  return (
    <div class="otl-nfl-men">
      <span class="otl-nfl-whose" aria-hidden="true">
        {props.whose}
      </span>
      <ul aria-label={`${props.whose}, starting in this game`}>
        {props.players.slice(0, MOST).map((player) => (
          <li
            key={player.playerId}
            class="ot-taps"
            data-drive={driveOf(player.drive)}
            data-theirs={props.whose === "Theirs" || undefined}
          >
            <Tap player={player} size="s" />
            <span class="otl-nfl-man">
              <span>{shortName(player.name, player.position)}</span> <Points player={player} />
            </span>
          </li>
        ))}
        {more > 0 && (
          <li>
            +{more}
            <span class="otl-sr"> more</span>
          </li>
        )}
      </ul>
    </div>
  );
}

/** Where the game stands, at the right of its score, and the way into it: the button's
 * touch area is the whole card. */
function State(props: {
  readonly game: NflGameOut;
  readonly onOpen?: ((home: string) => void) | undefined;
}): JSX.Element {
  const { game, onOpen } = props;
  const { now, channel } = stateParts(game);
  const played = game.state !== "postponed" && game.state !== "canceled";
  return (
    <div class="otl-nfl-state">
      <p>
        {now} {channel !== null && <small>{channel}</small>}
      </p>
      {onOpen !== undefined && played && (
        <button type="button" class="otl-nfl-open ot-cover" onClick={() => onOpen(game.home)}>
          <span class="otl-sr">
            {game.state === "before" ? "Who is expected to start" : "Players and points"} in{" "}
            {game.away} at {game.home}
          </span>
          <Icon name="chevron-right" />
        </button>
      )}
    </div>
  );
}

function Game(props: {
  readonly game: NflGameOut;
  readonly sides: Sides;
  readonly onOpen?: ((home: string) => void) | undefined;
}): JSX.Element {
  const { game } = props;
  const here = inGame(props.sides, game.away, game.home);
  return (
    <li class="ots-card" data-nfl={game.home}>
      <div class="otl-nfl-top">
        <div class="otl-nfl-clubs">
          <Club game={game} side="away" />
          <span class="otl-sr">at</span>
          <Club game={game} side="home" />
        </div>
        <State game={game} onOpen={props.onOpen} />
      </div>
      {game.redZone && <p class="otl-nfl-near">Near the goal line</p>}
      <div class="otl-nfl-sides">
        <Men whose="Yours" players={here.mine} />
        <Men whose="Theirs" players={here.theirs} />
      </div>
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
        {/* One flex item, or each link of the sentence becomes a line of its own. */}
        <span>
          No regular-season games right now. See the{" "}
          <a href="/app/nfl-playoffs/">playoff bracket</a> or the{" "}
          <a href="/app/playoff-pool/">playoff pool</a>.
        </span>
      </p>
    );
  return (
    <section class="otl-nfl" aria-labelledby="otl-nfl-title">
      <div class="otl-nfl-go">
        <h2 id="otl-nfl-title" data-page-heading>
          Week {games.week}
        </h2>
        <a href="/app/picks/">Pick the winners</a>
        <a href="/app/standings/">NFL standings</a>
      </div>
      {!games.scores && <p class="otl-note">Scores aren't available right now.</p>}
      {grouped(games.games, sides).map((group) => (
        <div key={group.head} class="otl-nfl-week">
          <h3 class="otl-group">{group.head}</h3>
          <ul class="otl-nfl-list">
            {group.games.map((game) => (
              <Game key={game.home} game={game} sides={sides} onOpen={props.onOpen} />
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
  const { sides, leagueId, settled } = useSides(props, shownWeek);
  const game = useOpenGame();
  // My players' games stand first: drawn without them, every card would then change places.
  const hold = useHold(answer?.kind === "ok", settled);
  if (answer === null || hold) return <Loading>Reading this week's games…</Loading>;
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

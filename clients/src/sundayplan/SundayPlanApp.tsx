/**
 * "Your Sunday, hour by hour" (issue #2225): which game to turn on, over all your leagues.
 * A page only: the list of your leagues, each one's lineups, and the week's NFL games.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { kickoffHeading } from "../league/nfl-words";
import { leagueKey, type MyLeague, type YahooAsk } from "../league/all-leagues";
import { myUsername } from "../league/league-count";
import { useLiveRead } from "../league/keep-current";
import { loadNflGames, type LoadedNfl } from "../league/nfl-load";
import { askAgainIn } from "../league/nfl-words";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { yahooAsk } from "../league/yahoo-ask";
import { Tap } from "../player/Tap";
import { useKnownProbe } from "../site/account-probe";
import { AgainButton } from "../site/AgainButton";
import { ClubLink } from "../site/ClubLink";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import {
  byWeight,
  early,
  gameRows,
  men,
  slots,
  todos,
  type GameRow,
  type Man,
  type ToDo,
  type Week,
} from "./model";
import { playing, useLeagues, useWeeks, type Source } from "./use-weeks";
import { heldLine, lineupHref, pointsLine, scoreLine, SIDES, stateLine, weightLine } from "./words";
import type { NflGamesOut } from "../core/api.gen";

export interface SundayPlanProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
}

const LINE = "Which game to turn on, over all your leagues.";

function useGames(props: SundayPlanProps, token: string) {
  const { fetch, serverUrl, now } = props;
  return useLiveRead<LoadedNfl>({
    key: [serverUrl, token].join("\u0000"),
    read: () => loadNflGames(fetch, serverUrl, token),
    now,
    pace: (shown) => (shown.kind === "ok" ? askAgainIn(shown.games.games, now()) : null),
  });
}

export function SundayPlanApp(props: SundayPlanProps): JSX.Element {
  const { storage, fetch, serverUrl } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const yahoo: YahooAsk = yahooAsk(storage, useKnownProbe()?.yahoo === true);
  const source: Source = { fetch, serverUrl, token, username: myUsername(storage), yahoo };
  const games = useGames(props, token);
  const mine = useLeagues(source);
  const needsKey =
    games.loaded?.kind === "needs-key" ? games.loaded : (mine?.needsKey ?? undefined);
  const signedOut = useSignedOut(token, needsKey !== undefined);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  if (signedOut) {
    return <SignInPage page="league" wrongKey={needsKey?.wrongKey === true} onKey={useKey} />;
  }
  const answer = games.loaded;
  return (
    <div class="ots-frame">
      <PageHeader page="league" heading="Your Sunday" line={LINE} />
      <p class="osp-back">
        <a class="ot-btn" href="/app/league/">
          Your leagues
        </a>
      </p>
      {answer === null || mine === null ? (
        <Loading shape="rows">Reading your leagues…</Loading>
      ) : answer.kind !== "ok" ? (
        <Problem
          page
          what="this week's games"
          message={"message" in answer ? answer.message : "We couldn't read this week's games."}
          onRetry={games.refresh}
        />
      ) : (
        <Plan
          source={source}
          games={answer.games}
          leagues={playing(mine.leagues)}
          unlisted={mine.failed.length > 0}
          now={props.now}
        />
      )}
      <SiteFooter />
    </div>
  );
}

interface PlanProps {
  readonly source: Source;
  readonly games: NflGamesOut;
  readonly leagues: readonly MyLeague[];
  /** A site's list of leagues couldn't be read. */
  readonly unlisted: boolean;
  readonly now: () => number;
}

/** The order rows stand in: as they arrive while leagues are read, then by what matters.
 * A page someone has scrolled keeps its rows until they ask. */
function useRank(rows: readonly GameRow[], done: boolean) {
  const arrived = useRef<string[]>([]);
  const [ranked, setRanked] = useState<readonly string[] | null>(null);
  for (const row of rows) {
    if (!arrived.current.includes(row.game.home)) arrived.current.push(row.game.home);
  }
  const best = byWeight(rows);
  const first = useRef(true);
  if (done && first.current) {
    first.current = false;
    if (window.scrollY < 80) setRanked(best);
  }
  return { rank: ranked ?? arrived.current, ranked: ranked !== null, sort: () => setRanked(best) };
}

function Plan(props: PlanProps): JSX.Element {
  const { games, leagues, now } = props;
  const live = games.games.some((game) => game.state === "on");
  const { reads, again } = useWeeks(props.source, leagues, games.week, live);
  const weeks = leagues.flatMap((league) => {
    const read = reads[leagueKey(league)];
    return read?.kind === "in" ? [read.week] : [];
  });
  const lost = leagues.filter((league) => reads[leagueKey(league)]?.kind === "lost");
  const left = leagues.filter((league) => reads[leagueKey(league)] === undefined).length;
  const done = left === 0;
  const rows = gameRows(games.games, men(weeks));
  const order = useRank(rows, done && rows.length > 0);
  if (games.week === null) return <p class="ots-status">The regular season is over.</p>;
  if (leagues.length === 0) return <NoLeagues unlisted={props.unlisted} />;
  return (
    <>
      <ToDos todos={todos(weeks, games.games, now())} />
      {early(games.games, now()) && <p class="osp-note">Lineups can change before kickoff.</p>}
      <p class="osp-note" role="status">
        {done
          ? `Counted ${weeks.length} of ${leagues.length} leagues.`
          : `Reading ${leagues.length - left + 1} of ${leagues.length} leagues…`}
      </p>
      <Lost leagues={lost} onAgain={again} />
      {done && !order.ranked && rows.length > 1 && (
        <button type="button" class="ot-btn" onClick={order.sort}>
          Put what matters most first
        </button>
      )}
      <Times games={games} rows={rows} weeks={weeks} rank={order.rank} ranked={order.ranked} />
      {done && rows.length === 0 && weeks.length > 0 && (
        <p class="ots-status">None of your leagues' starters play in a game this week.</p>
      )}
    </>
  );
}

function NoLeagues({ unlisted }: { readonly unlisted: boolean }): JSX.Element {
  return (
    <p class="ots-status">
      {unlisted
        ? "We couldn't read your leagues. Try again in a few minutes. "
        : "No league has a week to play. "}
      <a href="/app/league/">Your leagues</a>
    </p>
  );
}

function ToDos({ todos: list }: { readonly todos: readonly ToDo[] }): JSX.Element | null {
  if (list.length === 0) return null;
  return (
    <section class="ots-card osp-todo" aria-labelledby="osp-todo">
      <h2 id="osp-todo">Before kickoff</h2>
      <ul>
        {list.map(({ league, what }) => (
          <li key={`${leagueKey(league)} ${what}`}>
            <span>
              {league.name}: {what}
            </span>
            <a class="ot-btn" href={lineupHref(league)} aria-label={`Lineup, ${league.name}`}>
              Lineup
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Lost(props: {
  readonly leagues: readonly MyLeague[];
  readonly onAgain: () => void;
}): JSX.Element {
  return (
    <>
      {props.leagues.map((league) => {
        const said = `${league.name} isn't counted: we couldn't read it.`;
        return (
          <div class="osp-lost" key={leagueKey(league)}>
            <span>{said}</span>
            <AgainButton what={said} onClick={props.onAgain} />
          </div>
        );
      })}
    </>
  );
}

function Times(props: {
  readonly games: NflGamesOut;
  readonly rows: readonly GameRow[];
  readonly weeks: readonly Week[];
  readonly rank: readonly string[];
  readonly ranked: boolean;
}): JSX.Element {
  return (
    <>
      {slots(props.rows, kickoffHeading, props.rank).map((slot) => (
        <section key={slot.head} class="osp-slot">
          <h2>{slot.head}</h2>
          <ul>
            {slot.rows.map((row, i) => (
              <Game
                key={row.game.home}
                row={row}
                top={props.ranked && i === 0 && slot.rows.length > 1}
              />
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Game({ row, top }: { readonly row: GameRow; readonly top: boolean }): JSX.Element {
  const { game } = row;
  const score = scoreLine(game);
  const state = stateLine(game);
  return (
    <li class="ots-card osp-game" data-game={game.home}>
      <h3>
        <ClubLink code={game.away}>{game.away}</ClubLink> at{" "}
        <ClubLink code={game.home}>{game.home}</ClubLink>
      </h3>
      {top && <p class="osp-top">Matters most</p>}
      {(score !== "" || state !== "") && (
        <p class="osp-state">{[score, state].filter(Boolean).join(" · ")}</p>
      )}
      <p class="osp-weight">{weightLine(row.men, row.expected)}</p>
      {SIDES.map(([side, title]) => (
        <Men key={side} title={title} men={row.men.filter((man) => man.side === side)} />
      ))}
    </li>
  );
}

function Men(props: { readonly title: string; readonly men: readonly Man[] }): JSX.Element | null {
  if (props.men.length === 0) return null;
  return (
    <>
      <h4>{props.title}</h4>
      <ul class="osp-men">
        {props.men.map((man) => (
          <li key={man.key} class="ot-taps">
            <Tap player={man.player} />
            <span class="osp-who">
              <strong>{man.player.name}</strong> <small>{heldLine(man)}</small>
            </span>
            <span class="osp-points">{pointsLine(man.scored)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

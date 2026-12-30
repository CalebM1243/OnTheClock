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
import { Freshness, useLiveRead } from "../league/keep-current";
import { loadNflGames, type LoadedNfl } from "../league/nfl-load";
import { askAgainIn } from "../league/nfl-words";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { yahooAsk } from "../league/yahoo-ask";
import { PlayerOpener } from "../player/Tap";
import { useKnownProbe } from "../site/account-probe";
import { AgainButton } from "../site/AgainButton";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import {
  byWeight,
  early,
  gameRows,
  men,
  phaseOf,
  slots,
  todos,
  type GameRow,
  type Phase,
  type ToDo,
  type Week,
} from "./model";
import { playing, useLeagues, useWeeks, type Source } from "./use-weeks";
import { Game } from "./GameCard";
import { countedLine, lineupHref, shortName } from "./words";
import { isFresh, nearNow, staleAt, turnWords, usePinned, withPinned } from "./near";
import { useCalmly } from "../league/goal-line";
import type { NflGamesOut } from "../core/api.gen";

export interface SundayPlanProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
  /** Where its links lead, where that isn't the person's own League page (the sample). */
  readonly links?: Links;
}

interface Links {
  readonly back: { readonly href: string; readonly label: string };
  readonly lineup: (league: MyLeague) => string;
}

const OWN: Links = { back: { href: "/app/league/", label: "Your leagues" }, lineup: lineupHref };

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
  const { storage, fetch, serverUrl, links = OWN } = props;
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
    return <SignInPage page="sunday" wrongKey={needsKey?.wrongKey === true} onKey={useKey} />;
  }
  const answer = games.loaded;
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Your Sunday" help="sundayplan" line={LINE} />
      <p class="osp-back">
        <a class="ot-btn" href={links.back.href}>
          {links.back.label}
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
        <PlayerOpener platform="sleeper" {...{ serverUrl, storage, fetch, token }}>
          <Freshness read={games} what="newer scores" />
          <Plan
            source={source}
            games={answer.games}
            leagues={playing(mine.leagues)}
            unlisted={mine.failed.length > 0}
            now={props.now}
            lineup={links.lineup}
          />
        </PlayerOpener>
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
  readonly lineup: Links["lineup"];
}

/** The order rows stand in: as they arrive while leagues are read, then by what matters.
 * A page someone has scrolled keeps its rows until they ask, and a game that starts or ends
 * while the page is open keeps its place until then. */
function useRank(rows: readonly GameRow[], done: boolean) {
  const arrived = useRef<string[]>([]);
  const held = useRef(new Map<string, Phase>());
  const [ranked, setRanked] = useState<readonly string[] | null>(null);
  for (const row of rows) {
    if (!arrived.current.includes(row.game.home)) arrived.current.push(row.game.home);
    if (!held.current.has(row.game.home)) held.current.set(row.game.home, phaseOf(row.game));
  }
  const best = byWeight(rows);
  const first = useRef(true);
  if (done && first.current) {
    first.current = false;
    if (window.scrollY < 80) setRanked(best);
  }
  return {
    rank: ranked ?? arrived.current,
    ranked: ranked !== null,
    phase: (row: GameRow): Phase => held.current.get(row.game.home) ?? phaseOf(row.game),
    moved: rows.some((row) => held.current.get(row.game.home) !== phaseOf(row.game)),
    sort: () => {
      held.current = new Map(rows.map((row) => [row.game.home, phaseOf(row.game)]));
      setRanked([...best]);
    },
  };
}

type Order = ReturnType<typeof useRank>;

function Reorder(props: { readonly order: Order; readonly rows: number }): JSX.Element | null {
  const { order } = props;
  if (!order.moved && (order.ranked || props.rows < 2)) return null;
  return (
    <button type="button" class="ot-btn" onClick={order.sort}>
      {order.moved ? "Update the order" : "Put what matters most first"}
    </button>
  );
}

/** How each league ended, once every game on the page is over. */
function Ended(props: {
  readonly rows: readonly GameRow[];
  readonly weeks: readonly Week[];
  readonly lineup: Links["lineup"];
}): JSX.Element | null {
  const { rows } = props;
  if (rows.length === 0 || rows.some((row) => phaseOf(row.game) !== "over")) return null;
  return (
    <ul class="ots-card osp-ended" aria-label="How your leagues ended">
      {props.weeks.map(({ league, result }) => (
        <li key={leagueKey(league)}>
          <a href={props.lineup(league)}>
            {league.name}: {result ?? "see the score"}
          </a>
        </li>
      ))}
    </ul>
  );
}

function Plan(props: PlanProps): JSX.Element {
  const { games, leagues, now } = props;
  const { reads, again } = useWeeks(props.source, leagues, games.week, games.games, now);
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
  if (!done && rows.length === 0) return <Loading shape="rows">Reading your lineups…</Loading>;
  return (
    <>
      <ToDos
        todos={todos(weeks, games.games, now())}
        many={leagues.length > 1}
        lineup={props.lineup}
      />
      {early(games.games, now()) && <p class="osp-note">Lineups can change before kickoff.</p>}
      <p class="osp-note" role="status">
        {countedLine(leagues, weeks.length, left)}
      </p>
      <Lost leagues={lost} onAgain={again} />
      {done && <Reorder order={order} rows={rows.length} />}
      {done && <Ended rows={rows} weeks={weeks} lineup={props.lineup} />}
      <Times rows={rows} order={order} many={leagues.length > 1} now={now()} asOf={games.asOf} />
      {games.games.some((game) => game.channel !== null) && rows.length > 0 && (
        <p class="osp-note">Channels are the ones most places get.</p>
      )}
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

function ToDos(props: {
  readonly todos: readonly ToDo[];
  readonly many: boolean;
  readonly lineup: Links["lineup"];
}): JSX.Element | null {
  const { todos: list, many } = props;
  if (list.length === 0) return null;
  return (
    <section class="ots-card osp-todo" aria-labelledby="osp-todo">
      <h2 id="osp-todo">Before kickoff</h2>
      <ul>
        {list.map(({ league, what }) => (
          <li key={`${leagueKey(league)} ${what}`}>
            <span>{many ? `${league.name}: ${what}` : what}</span>
            <a
              class="ot-btn"
              href={props.lineup(league)}
              aria-label={many ? `Lineup, ${league.name}` : undefined}
            >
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

interface TimesProps {
  readonly rows: readonly GameRow[];
  readonly order: Order;
  readonly many: boolean;
  readonly now: number;
  /** When the scores were read: old news says nothing of the goal line. */
  readonly asOf: string | null;
}

/** The games being played, those to come by kickoff, and the finished ones behind a tap. */
function Times(props: TimesProps): JSX.Element {
  const { order, rows } = props;
  const most = Math.max(0, ...rows.map((row) => row.expected));
  const fresh = isFresh(props.asOf, props.now);
  const near = nearNow(rows, fresh);
  const pinned = usePinned(rows, near, props.now, staleAt(props.asOf));
  const turn = (row: GameRow): string | undefined => {
    const man = near.get(row.game.home);
    return man && turnWords(shortName(man.player.name), row.game.channel);
  };
  const first = rows.find((row) => near.has(row.game.home));
  const said = useCalmly(first === undefined ? "" : (turn(first) ?? ""));
  const in_ = (phase: Phase): readonly GameRow[] =>
    rows.filter((row) => order.phase(row) === phase);
  const place = (row: GameRow): number => order.rank.indexOf(row.game.home);
  const coming = (rest: readonly GameRow[]) => {
    const on = rest.filter((row) => order.phase(row) === "on").sort((a, b) => place(a) - place(b));
    const later = rest.filter((row) => order.phase(row) === "coming");
    const head = pinned.size > 0 ? "Also on now" : "On now";
    return [
      ...(on.length > 0 ? [{ head, rows: on }] : []),
      ...slots(later, kickoffHeading, order.rank),
    ];
  };
  const active = rows.filter((row) => order.phase(row) !== "over");
  const over = in_("over");
  const card = (row: GameRow, top: boolean): JSX.Element => (
    <Game
      key={row.game.home}
      row={row}
      top={top}
      turn={turn(row)}
      fresh={fresh}
      most={most}
      many={props.many}
    />
  );
  return (
    <>
      <p class="ot-sr" role="status">
        {said}
      </p>
      {withPinned(active, pinned, coming).map((slot) => (
        <section key={slot.head} class="osp-slot">
          <h2>{slot.head}</h2>
          <ul>
            {slot.rows.map((row, i) =>
              card(row, !slot.pinned && order.ranked && i === 0 && slot.rows.length > 1),
            )}
          </ul>
        </section>
      ))}
      {over.length > 0 && (
        <details class="osp-done">
          <summary>
            {over.length === 1 ? "Finished, 1 game" : `Finished, ${over.length} games`}
          </summary>
          {slots(over, kickoffHeading, order.rank).map((slot) => (
            <section key={slot.head} class="osp-slot">
              <h2>{slot.head}</h2>
              <ul>{slot.rows.map((row) => card(row, false))}</ul>
            </section>
          ))}
        </details>
      )}
    </>
  );
}

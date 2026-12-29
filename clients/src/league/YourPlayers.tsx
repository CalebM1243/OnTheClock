/**
 * "Your players" (issue #2036), opened from "Your leagues": one row per player over all
 * your leagues. The other team's lineup and your bench are asked for only here, one league
 * after another as the cards are read, and kept 5 minutes like them.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { PlayerOpener, Tap, TapName, type TapPlayer } from "../player/Tap";
import { AgainButton } from "../site/AgainButton";
import { Empty } from "../site/Empty";
import { StatusTag } from "../ui/StatusTag";
import { Back } from "./Back";
import { dayAndTime } from "./move-row";
import {
  BUSY_MS,
  KEEP_MS,
  leagueKey,
  MAX_READ,
  type LeagueWeek,
  type MyLeague,
} from "./all-leagues";
import {
  bothWays,
  cheerFor,
  fromLineup,
  fromMatchup,
  hasOpponent,
  heldText,
  isOut,
  joinPlayers,
  pointsText,
  type LeagueRoster,
  type PlayerRow,
} from "./all-players";
import { loadBoth, type LoadedBoth } from "./both-load";
import { LEAGUES_LABEL } from "./league-count";
import { BEFORE_WEEK_ONE, TOO_MANY, type LeagueFetch } from "./load";
import { Loading } from "./Loading";
import { PicturesFrom } from "./pics";

interface Asked {
  readonly answer: LoadedBoth;
  readonly at: number;
}

/** Both lineups as last read, kept while the site is open. */
const asked = new Map<string, Asked>();

export const forgetBoth = (): void => asked.clear();

export interface YourPlayersProps {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: LeagueFetch;
  readonly storage: { getItem(key: string): string | null };
  readonly now: () => number;
  /** The leagues with a week to play, in the order listed. */
  readonly leagues: readonly MyLeague[];
  readonly weekOf: (league: MyLeague) => LeagueWeek | null;
  /** Read a league's week again. */
  readonly read: (league: MyLeague) => void;
  readonly onBack: () => void;
  /** Every league of yours has finished its season. */
  readonly ended?: boolean;
  /** No league has drafted yet; the soonest draft, if its date is known. */
  readonly undrafted?: { readonly draftAt: number | null } | undefined;
}

/** What one league adds: its players, that it couldn't be read, nothing, or not yet. */
type State =
  | { readonly kind: "in"; readonly roster: LeagueRoster }
  | { readonly kind: "lost" | "out" | "waiting" | "busy" }
  | { readonly kind: "ask"; readonly league: MyLeague };

const idOf = (props: YourPlayersProps, league: MyLeague): string =>
  [props.serverUrl, props.token, league.username ?? "", leagueKey(league)].join(" ");

const rostered = (roster: LeagueRoster | null): State =>
  roster === null ? { kind: "lost" } : { kind: "in", roster };

function stateOf(props: YourPlayersProps, league: MyLeague): State {
  const week = props.weekOf(league);
  if (week === null || week.kind === "busy") return { kind: "waiting" };
  if (week.kind === "over") return { kind: "out" };
  if (week.kind === "quiet") return { kind: week.message === BEFORE_WEEK_ONE ? "out" : "lost" };
  if (week.kind !== "ok" || week.work.mine === null) return { kind: "lost" };
  if (isOut(week.work)) return { kind: "out" };
  if (!hasOpponent(week.work)) return rostered(fromLineup(league, week.work));
  const known = asked.get(idOf(props, league));
  if (known === undefined) return { kind: "ask", league };
  const { answer } = known;
  if (answer.kind === "ok") return rostered(fromMatchup(league, answer.both));
  return answer.kind === "problem" && answer.message === TOO_MANY
    ? { kind: "busy" }
    : { kind: "lost" };
}

/** Asks for both lineups of one league at a time, the next once this one is in. */
function useStates(props: YourPlayersProps, leagues: readonly MyLeague[]) {
  const [, draw] = useState(0);
  const redraw = (): void => draw((n) => n + 1);
  // What is older than 5 minutes is asked for again each time the list is opened.
  useState(() => {
    for (const [id, one] of asked) if (props.now() - one.at >= KEEP_MS) asked.delete(id);
  });
  const states = leagues.map((league) => stateOf(props, league));
  const next = states.find((state) => state.kind === "ask")?.league ?? null;
  const busy = states.some((state) => state.kind === "busy");
  const id = next === null ? null : idOf(props, next);
  useEffect(() => {
    if (next === null || id === null || busy) return undefined;
    let live = true;
    const { fetch, serverUrl, token } = props;
    const { platform, leagueId, username } = next;
    void loadBoth(fetch, serverUrl, token, platform, leagueId, username).then((answer) => {
      asked.set(id, { answer, at: props.now() });
      if (live) redraw();
    });
    return () => {
      live = false;
    };
  }, [id, busy]);
  useEffect(() => {
    if (!busy) return undefined;
    const timer = setTimeout(() => {
      for (const [key, { answer }] of asked) {
        if (answer.kind === "problem" && answer.message === TOO_MANY) asked.delete(key);
      }
      redraw();
    }, BUSY_MS);
    return () => clearTimeout(timer);
  }, [busy]);
  return { states, redraw };
}

const SITE_PATH = (league: MyLeague): string => {
  const path = `#lineup/${league.platform}/${league.leagueId}`;
  return league.platform === "sleeper" ? `${path}/${league.username ?? ""}` : path;
};

const PARTS = [
  ["starts", "you start him"],
  ["bench", "on your bench"],
  ["against", "plays against you"],
] as const;

/** He, with a league of yours that has him, on the site his id is from. */
function tapped(row: PlayerRow): TapPlayer {
  const league = [...row.starts, ...row.bench, ...row.against].find(
    (one) => one.platform === row.platform,
  );
  if (league === undefined) return { ...row.player, playerId: "" };
  const { platform, leagueId, username } = league;
  return { ...row.player, at: { platform, leagueId, username: username ?? "" } };
}

/** A row: he opens from its head, and under it the leagues he is in, each a way to that
 * league's lineup. */
function Row(props: { readonly row: PlayerRow; readonly oneLeague: boolean }): JSX.Element {
  const { row, oneLeague } = props;
  const { player } = row;
  const points = pointsText(row);
  return (
    <li class="olp-row">
      <div class="olp-line ot-taps">
        <PicturesFrom platform={row.platform}>
          <Tap player={tapped(row)} />
        </PicturesFrom>
        <span class="olp-words">
          <strong>{player.name}</strong> <span class="olp-club">{player.team}</span>{" "}
          {player.injury && <StatusTag status={player.injury} beside={player.name} />}
        </span>
        {points !== "" && <span class="olp-points">{points}</span>}
      </div>
      <details>
        <summary>
          <span class="olp-held">
            {heldText(row, oneLeague)}
            {row.against.length > 0 && <b> · Against you in {row.against.length}</b>}
          </span>
        </summary>
        <ul>
          {PARTS.flatMap(([part, words]) =>
            row[part].map((league) => (
              <li key={`${part} ${leagueKey(league)}`}>
                <a href={SITE_PATH(league)}>{league.name}</a>: {words}
              </li>
            )),
          )}
        </ul>
      </details>
    </li>
  );
}

/** "Cheer for" and "Both ways", each only when it has someone. */
function Short(props: {
  readonly title: string;
  readonly rows: readonly PlayerRow[];
  readonly words: (row: PlayerRow) => string;
}): JSX.Element | null {
  if (props.rows.length === 0) return null;
  return (
    <section class="ots-card olp-short">
      <h2>{props.title}</h2>
      <ul>
        {props.rows.map((row) => (
          <li key={row.key}>
            <strong>
              <TapName player={tapped(row)} />
            </strong>{" "}
            <span>{props.words(row)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Which leagues the list doesn't speak for. */
function Gaps(props: {
  readonly lost: readonly MyLeague[];
  readonly noBench: readonly MyLeague[];
  readonly onAgain: (league: MyLeague) => void;
}): JSX.Element {
  return (
    <>
      {props.lost.map((league) => {
        const said = `${league.name} isn't counted: we couldn't read it.`;
        return (
          <div class="ola-again" key={leagueKey(league)}>
            <span>{said}</span>
            <AgainButton what={said} onClick={() => props.onAgain(league)} />
          </div>
        );
      })}
      {props.noBench.map((league) => (
        <p class="ola-quiet" key={leagueKey(league)}>
          {league.name}: only your starters are counted.
        </p>
      ))}
    </>
  );
}

function List(props: {
  readonly rosters: readonly LeagueRoster[];
  /** You have only the one league, so no card counts leagues. */
  readonly oneLeague: boolean;
}): JSX.Element {
  const { rosters, oneLeague } = props;
  const rows = joinPlayers(rosters);
  const half = Math.ceil(rows.length / 2);
  const halves = [rows.slice(0, half), rows.slice(half)].filter((part) => part.length > 0);
  return (
    <>
      <div class="olp-shorts">
        {!oneLeague && (
          <Short title="Cheer for" rows={cheerFor(rows)} words={(row) => heldText(row)} />
        )}
        <Short
          title="Both ways"
          rows={bothWays(rows)}
          words={(row) => `Starts in ${row.starts.length}, against you in ${row.against.length}`}
        />
      </div>
      <div class="ots-card olp-list">
        {halves.map((part) => (
          <ul class="olp-half" key={part[0]?.key}>
            {part.map((row) => (
              <Row key={row.key} row={row} oneLeague={oneLeague} />
            ))}
          </ul>
        ))}
      </div>
    </>
  );
}

/** No league is in season, so there is nothing to count (issue #2500). */
function Ended({ onBack }: { readonly onBack: () => void }): JSX.Element {
  return (
    <div class="olp">
      <Back to={LEAGUES_LABEL} onBack={onBack} />
      <Empty heading="Your seasons are over" action={{ label: LEAGUES_LABEL, onClick: onBack }}>
        Your players are counted again once a league is in season.
      </Empty>
    </div>
  );
}

/** No league has drafted, so there is nobody to list and nothing to count (issue #2781). */
function Undrafted(props: {
  readonly draftAt: number | null;
  readonly now: number;
  readonly onBack: () => void;
}): JSX.Element {
  const { draftAt, now, onBack } = props;
  return (
    <div class="olp">
      <Back to={LEAGUES_LABEL} onBack={onBack} />
      <p class="ots-card">
        Your players show here after your draft.
        {draftAt !== null &&
          ` Your next draft is ${dayAndTime(new Date(draftAt).toISOString(), now)}.`}
      </p>
    </div>
  );
}

export function YourPlayers(props: YourPlayersProps): JSX.Element {
  const leagues = props.leagues.slice(0, MAX_READ);
  const { states, redraw } = useStates(props, leagues);
  const rosters = states.flatMap((state) => (state.kind === "in" ? [state.roster] : []));
  const left = states.filter((state) => state.kind === "ask" || state.kind === "waiting").length;
  const busy = states.some((state) => state.kind === "busy");
  const again = (league: MyLeague): void => {
    asked.delete(idOf(props, league));
    props.read(league);
    redraw();
  };
  const oneLeague = props.leagues.length === 1;
  if (props.ended === true && props.leagues.length === 0) return <Ended onBack={props.onBack} />;
  if (props.undrafted !== undefined) {
    return <Undrafted {...props.undrafted} now={props.now()} onBack={props.onBack} />;
  }
  return (
    <PlayerOpener
      platform="sleeper"
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      storage={props.storage}
    >
      <div class="olp">
        <Back to={LEAGUES_LABEL} onBack={props.onBack} />
        {busy ? (
          <p class="ola-quiet" role="status">
            Too many tries. Checking again in a minute.
          </p>
        ) : left > 0 ? (
          <Loading shape="rows">{`Reading ${leagues.length - left + 1} of ${leagues.length} leagues…`}</Loading>
        ) : (
          <>
            {!oneLeague && (
              <p class="ola-sum" role="status">
                Counted {rosters.length} of {props.leagues.length} leagues
              </p>
            )}
            <Gaps
              lost={leagues.filter((_, i) => states[i]?.kind === "lost")}
              noBench={rosters.filter((roster) => roster.noBench).map((roster) => roster.league)}
              onAgain={again}
            />
            <List rosters={rosters} oneLeague={oneLeague} />
          </>
        )}
      </div>
    </PlayerOpener>
  );
}

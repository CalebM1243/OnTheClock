/**
 * Rankings (issue #2196): this week's players, or the rest of the season's, in one order,
 * with no league needed. The numbers are the server's, in the scoring of "Your league".
 * With a league chosen, your players are marked and free ones are said.
 */
import type { JSX } from "preact";
import { KeptLine, useLast } from "../site/use-kept";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { RankedPlayer, Rankings } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { Tap, PlayerOpener } from "../player/Tap";
import { Empty } from "../site/Empty";
import { upTo, useKept } from "../site/keep-choice";
import { KeyForm } from "../site/KeyForm";
import { loadSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { wasSignedIn } from "../site/signed-in-note";
import { useAddedRows } from "../ui/added-rows";
import { focusHeading } from "../site/AgainButton";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import {
  loadRankings,
  rankingsPath,
  type Choice,
  type Loaded,
  type Position,
  type Scoring,
  type Span,
} from "./load";
import { amongWords, asked, query, shownOf, SHOWS, type Show } from "./show";
import { loadWhose, loadWhoseLine, type Whose } from "./whose";
import { teamWash } from "../ui/team-colors";
import { PlayerMeta } from "../ui/PlayerMeta";
import { FOUR, useWide } from "./columns";
import { WHY_RANKINGS } from "../site/why-differ";

export interface RankingsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** The address's query, which may name what to show. */
  readonly search?: string;
}

const POSITIONS: readonly (readonly [Position, string])[] = [
  ["QB", "QB"],
  ["RB", "RB"],
  ["WR", "WR"],
  ["TE", "TE"],
  ["FLEX", "Flex"],
  ["K", "K"],
  ["DEF", "DEF"],
];
const SPANS: readonly (readonly [Span, string])[] = [
  ["week", "This week"],
  ["rest", "Rest of season"],
];
const SCORINGS: readonly (readonly [Scoring, string])[] = [
  ["ppr", "PPR"],
  ["half", "Half PPR"],
  ["std", "Standard"],
];
/** Stands under the title until the week is known, so nothing moves when it is. */
export const LINE = "This week. Sleeper's projections with our injury changes.";
/** How old a kept list may be shown. */
const KEPT_MS = 10 * 60_000;
/** Rows shown at first, and added by each "Show more". */
export const PAGE = 50;

/** The scoring and tight end bonus of "Your league", as the server takes them. */
function own(storage: TextStore): Pick<Choice, "scoring" | "tePremium"> {
  const { scoring, tePremium } = loadSetup(storage);
  const bonus = tePremium >= 0.75 ? "1" : tePremium >= 0.25 ? "0.5" : "0";
  return { scoring, tePremium: bonus };
}

/** A gap this large between neighbours starts a new group. */
function breaksAfter(above: number, below: number, top: number): boolean {
  return above - below >= Math.max(1, top * 0.07);
}

export function RankingsApp(props: RankingsAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [first] = useState(() => asked(props.search ?? ""));
  const [show, setShow] = useState<Show>(first.show);
  const wide = useWide();
  const [picked, setChoice] = useState<Choice>(() => ({
    position: "four",
    span: "week",
    ...own(storage),
    ...(first.position === undefined ? {} : { position: first.position }),
    ...(first.span === undefined ? {} : { span: first.span }),
    ...(first.scoring === undefined ? {} : { scoring: first.scoring }),
  }));
  // The four columns need a wide screen: a narrow one starts where it always has.
  const choice = useMemo<Choice>(
    () => (picked.position === "four" && !wide ? { ...picked, position: "FLEX" } : picked),
    [picked, wide],
  );
  const [attempt, setAttempt] = useState(0);
  const { whose, teams } = useWhose(props, token);
  useAddress(query(show, choice, { picked, scoring: own(storage).scoring }));
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "rankings",
    of: rankingsPath(choice),
    // The list says scores of games being played: an old one must not pass for them.
    keptFor: KEPT_MS,
    read: () => loadRankings(fetch, serverUrl, token, choice),
    again: [fetch, serverUrl, attempt],
  });

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="rankings" wrongKey={wrong} onKey={useKey} current="/app/rankings/" />;
  }
  const pick = (change: Partial<Choice>): void => setChoice((was) => ({ ...was, ...change }));
  const said = [line(loaded), teams].filter(Boolean).join(" ");
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader page="rankings" line={said || LINE} />
          <div class="ots-page">
            {!isClosed(loaded) && <Pickers choice={choice} wide={wide} onPick={pick} />}
            {whose && (
              <div class="otrk-show">
                <Choices label="Whose players" options={SHOWS} value={show} onPick={setShow} />
              </div>
            )}
            <KeptLine shown={kept} what="the rankings" onRetry={() => setAttempt((n) => n + 1)} />
            <Body
              loaded={loaded}
              choice={choice}
              whose={whose}
              show={show}
              onKey={useKey}
              onPosition={(position) => pick({ position })}
              onRetry={() => setAttempt((n) => n + 1)}
            />
          </div>
          <SiteFooter current="/app/rankings/" />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

/** Who has whom: `undefined` while it is being read, `null` when nobody can be marked. */
function useWhose(
  props: RankingsAppProps,
  token: string,
): { readonly whose: Whose | null | undefined; readonly teams: string | null } {
  const { serverUrl, storage, fetch } = props;
  const [whose, setWhose] = useState<Whose | null | undefined>(undefined);
  const [teams, setTeams] = useState<string | null>(null);
  useEffect(() => {
    if (token === "" && !wasSignedIn(storage)) {
      setWhose(null);
      return;
    }
    let live = true;
    void loadWhose(storage, fetch, serverUrl, token).then((found) => {
      if (!live) return;
      setWhose(() => found);
      if (found === null) return;
      void loadWhoseLine(storage, fetch, serverUrl, token).then((words) => {
        if (live) setTeams(words);
      });
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token]);
  return { whose, teams };
}

/** Keep the choice in the address, adding nothing to the history. */
function useAddress(search: string): void {
  useEffect(() => {
    if (location.search === search) return;
    history.replaceState(history.state, "", `${location.pathname}${search}`);
  }, [search]);
}

/** Out of season there is nothing to choose between. */
const isClosed = (loaded: Loaded | null): boolean =>
  loaded?.kind === "ok" && loaded.rankings.closed !== null;

function line(loaded: Loaded | null): string | undefined {
  if (loaded?.kind !== "ok" || loaded.rankings.closed !== null) return undefined;
  const { week, weeks } = loaded.rankings;
  if (weeks <= 1) return `Week ${week}. Sleeper's projections with our injury changes.`;
  return `Weeks ${week} to ${week + weeks - 1}. Your league may end earlier.`;
}

function Choices<T extends string>(props: {
  readonly label: string;
  readonly options: readonly (readonly [T, string])[];
  readonly value: T;
  readonly onPick: (value: T) => void;
}): JSX.Element {
  return (
    <div class="ot-chips" role="group" aria-label={props.label}>
      {props.options.map(([value, text]) => (
        <button
          key={value}
          type="button"
          aria-pressed={props.value === value}
          onClick={() => props.onPick(value)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function Pickers(props: {
  readonly choice: Choice;
  readonly wide: boolean;
  readonly onPick: (change: Partial<Choice>) => void;
}): JSX.Element {
  const { choice, wide, onPick } = props;
  return (
    <div class="otrk-pickers">
      <Choices
        label="Which weeks"
        options={SPANS}
        value={choice.span}
        onPick={(span) => onPick({ span })}
      />
      <select
        aria-label="Scoring"
        value={choice.scoring}
        onChange={(e) => {
          const picked = SCORINGS.find(([value]) => value === e.currentTarget.value);
          if (picked !== undefined) onPick({ scoring: picked[0] });
        }}
      >
        {SCORINGS.map(([value, name]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </select>
      <Choices
        label="Position"
        options={wide ? [["four", "All"] as const, ...POSITIONS] : POSITIONS}
        value={choice.position}
        onPick={(position) => onPick({ position })}
      />
    </div>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly choice: Choice;
  readonly whose: Whose | null | undefined;
  readonly show: Show;
  readonly onKey: (key: string) => void;
  readonly onPosition: (position: Position) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Ranking the players…</Loading>;
  if (loaded.kind === "needs-key") {
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  }
  if (loaded.kind === "problem") {
    return <Problem page what="rankings" message={loaded.message} onRetry={props.onRetry} />;
  }
  const { rankings } = loaded;
  if (rankings.closed !== null) {
    return (
      <Empty
        heading="No rankings now"
        action={{ label: "Draft ranks are on the Board", href: "/app/board/" }}
      >
        {rankings.closed}
      </Empty>
    );
  }
  if (rankings.players.length === 0) {
    return <p class="ots-card">Nobody at this position has points expected.</p>;
  }
  const { show, whose, choice } = props;
  // A filtered list waits for the teams; without them it is everyone.
  if (show !== "all" && whose === undefined) {
    return <Loading shape="rows">Reading your league's teams…</Loading>;
  }
  const players = shownOf(rankings.players, show, whose ?? null);
  const filtered = show !== "all" && whose ? show : null;
  return (
    <>
      <Ranked
        rankings={rankings}
        players={players}
        choice={choice}
        filtered={filtered}
        whose={whose ?? null}
        onPosition={props.onPosition}
      />
      <p class="ots-meaning">{WHY_RANKINGS}</p>
    </>
  );
}

/** The list that was asked for: the four positions side by side, or one. */
function Ranked(props: {
  readonly rankings: Rankings;
  readonly players: readonly RankedPlayer[];
  readonly choice: Choice;
  readonly filtered: "mine" | "free" | null;
  readonly whose: Whose | null;
  readonly onPosition: (position: Position) => void;
}): JSX.Element | null {
  const { rankings, players, choice, filtered, whose } = props;
  if (choice.position === "four") {
    return (
      <Columns
        rankings={rankings}
        players={players}
        filtered={filtered}
        whose={whose}
        onPosition={props.onPosition}
      />
    );
  }
  const key = `${choice.position} ${choice.span} ${choice.scoring} ${filtered ?? "all"}`;
  return (
    <>
      {filtered !== null && (
        <p class="otrk-among">
          {amongWords(filtered, choice.position, players.length, rankings.players.length)}
        </p>
      )}
      {players.length > 0 && (
        <List
          key={key}
          rankings={rankings}
          players={players}
          groups={filtered === null}
          whose={whose}
        />
      )}
    </>
  );
}

/** The best at four positions side by side, each with a way to its whole list. */
function Columns(props: {
  readonly rankings: Rankings;
  /** Those the choice leaves. */
  readonly players: readonly RankedPlayer[];
  readonly filtered: "mine" | "free" | null;
  readonly whose: Whose | null;
  readonly onPosition: (position: Position) => void;
}): JSX.Element {
  const { players, filtered } = props;
  const { weeks } = props.rankings;
  return (
    <div class="otrk otrk-four">
      {FOUR.map(([position, name]) => (
        <section key={position} class="ots-card" aria-labelledby={`otrk-${position}`}>
          <h2 id={`otrk-${position}`} class="op-pos" data-pos={position}>
            {name}
          </h2>
          {filtered !== null && (
            <p class="otrk-among">
              {amongWords(
                filtered,
                position,
                players.filter((player) => player.position === position).length,
                props.rankings.players.filter((player) => player.position === position).length,
              )}
            </p>
          )}
          <Rows
            players={players.filter((player) => player.position === position)}
            groups={filtered === null}
            whose={props.whose}
            week={weeks <= 1}
          />
          <button
            type="button"
            class="ot-btn"
            onClick={() => {
              // The columns, and this button, go away with them.
              focusHeading();
              props.onPosition(position);
            }}
          >
            All {name.toLowerCase()}
          </button>
        </section>
      ))}
    </div>
  );
}

function Rows(props: {
  readonly players: readonly RankedPlayer[];
  readonly whose: Whose | null;
  readonly week: boolean;
  /** Mark the large gaps: only where neighbours on screen are neighbours in rank. */
  readonly groups: boolean;
  /** How many of them are listed; all when not said. */
  readonly shown?: number;
}): JSX.Element {
  const { players } = props;
  const top = players[0]?.points ?? 0;
  return (
    <ol class="otrk-list">
      {players.slice(0, props.shown).map((player, at) => {
        const next = players[at + 1];
        return (
          <Row
            key={player.playerId}
            player={player}
            mark={props.whose?.(player) ?? null}
            gap={props.groups && next !== undefined && breaksAfter(player.points, next.points, top)}
            week={props.week}
          />
        );
      })}
    </ol>
  );
}

function List(props: {
  readonly rankings: Rankings;
  readonly players: readonly RankedPlayer[];
  readonly groups: boolean;
  readonly whose: Whose | null;
}): JSX.Element {
  const { players } = props;
  // Kept, so that a reload has the rows to come back to.
  const [shown, setShown] = useKept("rankings.shown", upTo(5_000), PAGE);
  const added = useAddedRows(shown);
  return (
    <section class="ots-card otrk" aria-label="Ranked players">
      <Rows
        players={players}
        groups={props.groups}
        shown={shown}
        whose={props.whose}
        week={props.rankings.weeks <= 1}
      />
      {players.length > shown && (
        <button
          type="button"
          class="ot-btn"
          onClick={(e) => {
            added(e.currentTarget, shown);
            setShown(shown + PAGE);
          }}
        >
          Show more
        </button>
      )}
    </section>
  );
}

/** Who he plays and when, or how that game is going. */
function gameWords(player: RankedPlayer): string {
  if (player.opponent === null) return "";
  const against = `${player.home === false ? "at" : "vs"} ${player.opponent}`;
  if (player.state === "over" || player.state === "playing") {
    const done = player.state === "over" ? "Final" : "Playing";
    const scored = player.scored === null ? "" : `, scored ${player.scored.toFixed(1)}`;
    return `${done} ${against}${scored}`;
  }
  if (player.kickoff === null) return against;
  const when = new Date(player.kickoff).toLocaleString(undefined, {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
  });
  return `${against}, ${when}`;
}

function Moved(props: { readonly move: number | null }): JSX.Element | null {
  const { move } = props;
  if (move === null || move === 0) return null;
  const places = Math.abs(move);
  return (
    <span class="otrk-move" data-up={move > 0}>
      <span aria-hidden="true">{move > 0 ? "▲" : "▼"}</span>
      <span class="ot-sr">{move > 0 ? "up" : "down"} </span>
      {places}
    </span>
  );
}

function Row(props: {
  readonly player: RankedPlayer;
  readonly mark: "yours" | "free" | null;
  /** A large gap to the next: a new group starts after this one. */
  readonly gap: boolean;
  readonly week: boolean;
}): JSX.Element {
  const { player, mark } = props;
  const game = props.week ? gameWords(player) : "";
  return (
    <li
      class="otrk-row ot-taps"
      data-gap={props.gap}
      data-state={props.week ? player.state : ""}
      style={{ "--team": teamWash(player.team) }}
    >
      <span class="otrk-rank">{player.rank}</span>
      <Tap
        player={{
          playerId: player.playerId,
          name: player.name,
          position: player.position,
          team: player.team,
          injury: player.injury,
        }}
      />
      <span class="otrk-words">
        <span class="otrk-name">
          {player.name}
          {mark !== null && <span class="otrk-mark">{mark === "yours" ? "Yours" : "Free"}</span>}
        </span>
        <PlayerMeta player={player} />
        {game !== "" && <span class="otrk-game">{game}</span>}
      </span>
      <span class="otrk-figs">
        <span class="otrk-points">
          {player.points.toFixed(1)}
          <span class="ot-sr"> expected points</span>
        </span>
        <Moved move={player.move} />
      </span>
    </li>
  );
}

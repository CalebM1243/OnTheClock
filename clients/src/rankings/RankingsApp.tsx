/**
 * Rankings (issue #2196): this week's players, or the rest of the season's, in one order,
 * with no league needed. The numbers are the server's, in the scoring of "Your league".
 * With a league chosen, your players are marked and free ones are said.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { RankedPlayer, Rankings } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { Tap, PlayerOpener } from "../player/Tap";
import { KeyForm } from "../site/KeyForm";
import { loadSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { wasSignedIn } from "../site/signed-in-note";
import { useAddedRows } from "../ui/added-rows";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import {
  loadRankings,
  type Choice,
  type Loaded,
  type Position,
  type Scoring,
  type Span,
} from "./load";
import { loadWhose, type Whose } from "./whose";
import { PlayerMeta } from "../ui/PlayerMeta";
import { FOUR, useWide } from "./columns";
import { WHY_RANKINGS } from "../site/why-differ";

export interface RankingsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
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
  const wide = useWide();
  const [picked, setChoice] = useState<Choice>(() => ({
    position: "four",
    span: "week",
    ...own(storage),
  }));
  // The four columns need a wide screen: a narrow one starts where it always has.
  const choice = useMemo<Choice>(
    () => (picked.position === "four" && !wide ? { ...picked, position: "FLEX" } : picked),
    [picked, wide],
  );
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const whose = useWhose(props, token);

  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRankings(fetch, serverUrl, token, choice).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, choice, attempt]);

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
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader page="rankings" line={line(loaded)} />
          <div class="ots-page">
            <Pickers choice={choice} wide={wide} onPick={pick} />
            <Body
              loaded={loaded}
              choice={choice}
              whose={whose}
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

function useWhose(props: RankingsAppProps, token: string): Whose | null {
  const { serverUrl, storage, fetch } = props;
  const [whose, setWhose] = useState<Whose | null>(null);
  useEffect(() => {
    if (token === "" && !wasSignedIn(storage)) return;
    let live = true;
    void loadWhose(storage, fetch, serverUrl, token).then((found) => {
      if (live) setWhose(() => found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token]);
  return whose;
}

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
      <Choices
        label="Position"
        options={wide ? [["four", "All"] as const, ...POSITIONS] : POSITIONS}
        value={choice.position}
        onPick={(position) => onPick({ position })}
      />
      <Choices
        label="Scoring"
        options={SCORINGS}
        value={choice.scoring}
        onPick={(scoring) => onPick({ scoring })}
      />
    </div>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly choice: Choice;
  readonly whose: Whose | null;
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
  if (rankings.closed !== null) return <p class="ots-card">{rankings.closed}</p>;
  if (rankings.players.length === 0) {
    return <p class="ots-card">Nobody at this position has points expected.</p>;
  }
  const key = `${props.choice.position} ${props.choice.span} ${props.choice.scoring}`;
  return (
    <>
      {props.choice.position === "four" ? (
        <Columns rankings={rankings} whose={props.whose} onPosition={props.onPosition} />
      ) : (
        <List key={key} rankings={rankings} whose={props.whose} />
      )}
      <p class="ots-meaning">{WHY_RANKINGS}</p>
    </>
  );
}

/** The best at four positions side by side, each with a way to its whole list. */
function Columns(props: {
  readonly rankings: Rankings;
  readonly whose: Whose | null;
  readonly onPosition: (position: Position) => void;
}): JSX.Element {
  const { players, weeks } = props.rankings;
  return (
    <div class="otrk otrk-four">
      {FOUR.map(([position, name]) => (
        <section key={position} class="ots-card" aria-labelledby={`otrk-${position}`}>
          <h2 id={`otrk-${position}`} class="op-pos" data-pos={position}>
            {name}
          </h2>
          <Rows
            players={players.filter((player) => player.position === position)}
            whose={props.whose}
            week={weeks <= 1}
          />
          <button type="button" class="ot-btn" onClick={() => props.onPosition(position)}>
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
            gap={next !== undefined && breaksAfter(player.points, next.points, top)}
            week={props.week}
          />
        );
      })}
    </ol>
  );
}

function List(props: { readonly rankings: Rankings; readonly whose: Whose | null }): JSX.Element {
  const { players } = props.rankings;
  const [shown, setShown] = useState(PAGE);
  const added = useAddedRows(shown);
  return (
    <section class="ots-card otrk" aria-label="Ranked players">
      <Rows players={players} shown={shown} whose={props.whose} week={props.rankings.weeks <= 1} />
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
    <li class="otrk-row ot-taps" data-gap={props.gap} data-state={props.week ? player.state : ""}>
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

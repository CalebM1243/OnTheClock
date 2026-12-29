/**
 * The best fantasy seasons of every year since 1999 (#2233), at `/app/seasons/`: one year's
 * best at a position, the best single seasons of all years, and one player's seasons. In a
 * standard scoring or in the chosen league's. Nothing here is advice.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { SeasonLeaders, SeasonRow } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { PageHeader } from "../site/PageHeader";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Skeleton } from "../site/Skeleton";
import { SiteFooter } from "../ui/SiteNav";
import { PlayerPic } from "../ui/PlayerPic";
import {
  chosenLeague,
  loadSeasons,
  seasonsPath,
  type Choices,
  type League,
  type Position,
  type Read,
  type Scoring,
} from "./load";

export interface SeasonsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** The page's own query: `?player=…&position=…` opens one player's seasons. */
  readonly query?: string;
}

const POSITIONS: readonly Position[] = ["QB", "RB", "WR", "TE", "K"];
const ONE: Record<Position, string> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "wide receivers",
  TE: "tight ends",
  K: "kickers",
};
const SCORINGS: readonly (readonly [Scoring, string])[] = [
  ["league", "Your league"],
  ["ppr", "PPR"],
  ["half", "Half PPR"],
  ["std", "Standard"],
];

export function SeasonsApp(props: SeasonsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="seasons" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Best seasons"
        help="seasons"
        line="The best fantasy seasons of every year since 1999."
      />
      <div class="ots-page">
        <Seasons {...props} token={token} onLock={setLocked} />
      </div>
      <SiteFooter from="seasons" />
    </div>
  );
}

interface Held {
  readonly path: string;
  readonly read: Read;
  /** What was asked for, so a list is never headed by the next question's words. */
  readonly choices: Choices;
}

/** What was last read for an address; a new address reads again. */
function useRead(
  props: SeasonsAppProps & { readonly token: string },
  path: string,
  choices: Choices,
): { readonly held: Held | null; readonly stale: boolean; readonly again: () => void } {
  const { fetch, serverUrl, token } = props;
  const [held, setHeld] = useState<Held | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    void loadSeasons(fetch, serverUrl, token, path).then((read) => {
      if (live) setHeld({ path, read, choices });
    });
    return () => {
      live = false;
    };
  }, [path, token, attempt]);
  const again = (): void => {
    setHeld(null);
    setAttempt(attempt + 1);
  };
  return { held, stale: held?.path !== path, again };
}

/** What the address asks for: one player's seasons where it names him, else this list. */
function asked(query: string): Pick<Choices, "view" | "player" | "position"> {
  const named = new URLSearchParams(query);
  const player = named.get("player");
  const position = POSITIONS.find((p) => p === named.get("position")) ?? "RB";
  return player !== null && /^\d{2}-\d{7}$/.test(player)
    ? { view: "player", player, position }
    : { view: "season", player: null, position };
}

function Seasons(
  props: SeasonsAppProps & { readonly token: string; readonly onLock: (wrong: boolean) => void },
): JSX.Element {
  const [league] = useState(() => chosenLeague(props.storage));
  const [choices, setChoices] = useState<Choices>(() => ({
    season: null,
    per: "total",
    scoring: league === null ? "half" : "league",
    ...asked(props.query ?? ""),
  }));
  const change = (next: Partial<Choices>): void => setChoices({ ...choices, ...next });
  const { held, stale, again } = useRead(props, seasonsPath(choices, league), choices);
  const read = held?.read ?? null;
  if (read?.kind === "needs-key") {
    return <Locked wrongKey={read.wrongKey} onLock={props.onLock} />;
  }
  const answer = read?.kind === "ok" ? read.answer : null;
  return (
    <>
      <Controls choices={choices} league={league} answer={answer} onChange={change} />
      {read === null && <Skeleton shape="rows" />}
      {read?.kind === "problem" && (
        <section class="ots-card">
          <p role="alert">{read.message}</p>
          <button type="button" class="ot-btn" onClick={again}>
            Try again
          </button>
        </section>
      )}
      {answer !== null && held !== null && (
        <Result answer={answer} choices={held.choices} busy={stale} onChange={change} />
      )}
    </>
  );
}

function Segments<T extends string>(props: {
  readonly label: string;
  readonly options: readonly (readonly [T, string])[];
  readonly chosen: T;
  readonly onChoose: (value: T) => void;
}): JSX.Element {
  return (
    <div class="ot-seg" role="group" aria-label={props.label}>
      {props.options.map(([value, words]) => (
        <button
          key={value}
          type="button"
          aria-pressed={value === props.chosen}
          onClick={() => props.onChoose(value)}
        >
          {words}
        </button>
      ))}
    </div>
  );
}

function Controls(props: {
  readonly choices: Choices;
  readonly league: League | null;
  readonly answer: SeasonLeaders | null;
  readonly onChange: (next: Partial<Choices>) => void;
}): JSX.Element {
  const { choices, league, answer, onChange } = props;
  return (
    <section class="ots-card otse-controls">
      <Segments
        label="What to list"
        options={[
          ["season", "One year"],
          ["best", "Best ever"],
        ]}
        chosen={choices.view === "player" ? "season" : choices.view}
        onChoose={(view) => onChange({ view, player: null })}
      />
      <Segments
        label="Position"
        options={POSITIONS.map((p) => [p, p] as const)}
        chosen={choices.position}
        onChoose={(position) =>
          onChange({ position, view: choices.view === "player" ? "season" : choices.view })
        }
      />
      {choices.view === "season" && answer !== null && (
        <Year answer={answer} season={choices.season ?? answer.season} onChange={onChange} />
      )}
      <Segments
        label="Points"
        options={[
          ["total", "Total"],
          ["game", "A game"],
        ]}
        chosen={choices.per}
        onChoose={(per) => onChange({ per })}
      />
      <label class="otse-scoring">
        <span>Scoring</span>
        <select
          value={choices.scoring}
          onChange={(e) => onChange({ scoring: e.currentTarget.value as Scoring })}
        >
          {SCORINGS.filter(([value]) => value !== "league" || league !== null).map(
            ([value, words]) => (
              <option key={value} value={value}>
                {words}
              </option>
            ),
          )}
        </select>
      </label>
      <button
        type="button"
        class="ot-btn otse-question"
        onClick={() => onChange({ view: "best", position: "TE", per: "total", player: null })}
      >
        The best season by a tight end
      </button>
    </section>
  );
}

function Year(props: {
  readonly answer: SeasonLeaders;
  readonly season: number;
  readonly onChange: (next: Partial<Choices>) => void;
}): JSX.Element {
  const { season, onChange } = props;
  const { first, last } = props.answer;
  const step = (by: number): void => onChange({ season: season + by });
  return (
    <div class="otse-year">
      <button type="button" class="ot-btn" disabled={season <= first} onClick={() => step(-1)}>
        <span aria-hidden="true">‹</span>
        <span class="ot-sr">Year before</span>
      </button>
      <label>
        <strong>{season}</strong>
        <input
          type="range"
          aria-label="Year"
          min={first}
          max={last}
          value={season}
          onChange={(e) => onChange({ season: Number(e.currentTarget.value) })}
        />
      </label>
      <button type="button" class="ot-btn" disabled={season >= last} onClick={() => step(1)}>
        <span aria-hidden="true">›</span>
        <span class="ot-sr">Year after</span>
      </button>
    </div>
  );
}

function title(answer: SeasonLeaders, choices: Choices): string {
  if (choices.view === "player") return answer.rows[0]?.name ?? "Seasons";
  const what = ONE[choices.position];
  if (choices.view === "best") return `The ${answer.rows.length} best seasons by ${what}`;
  return `Best ${what} of ${answer.season}`;
}

function note(answer: SeasonLeaders, choices: Choices): string {
  const parts = ["The whole regular season: 17 games since 2021, 16 before."];
  if (choices.per === "game") parts.push("Points a game counts seasons of 10 games or more.");
  if (choices.view === "player") {
    parts.push("Only years among the 60 best at the position are listed.");
  }
  if (answer.withoutBonuses) parts.push("Your league's bonuses aren't counted.");
  return parts.join(" ");
}

/** The heading takes focus when the list under it is swapped for a player's seasons and
 * back: the button that was pressed has gone with the old list. */
function useFocusOnSwap(view: string): { current: HTMLHeadingElement | null } {
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = useRef(view);
  useEffect(() => {
    if ((shown.current === "player") !== (view === "player")) heading.current?.focus();
    shown.current = view;
  }, [view]);
  return heading;
}

function Result(props: {
  readonly answer: SeasonLeaders;
  readonly choices: Choices;
  readonly busy: boolean;
  readonly onChange: (next: Partial<Choices>) => void;
}): JSX.Element {
  const { answer, choices, busy, onChange } = props;
  const heading = useFocusOnSwap(choices.view);
  return (
    <section class="ots-card" aria-busy={busy}>
      {choices.view === "player" && (
        <button
          type="button"
          class="ot-btn"
          onClick={() => onChange({ view: "season", player: null })}
        >
          Back to the list
        </button>
      )}
      <h2 ref={heading} tabIndex={-1}>
        {title(answer, choices)}
      </h2>
      <p class="otse-note">{note(answer, choices)}</p>
      {answer.closed !== null ? (
        <p>{answer.closed}</p>
      ) : (
        <ol class="otse-list">
          {answer.rows.map((row) => (
            <Row
              key={`${row.playerId}-${row.year}`}
              row={row}
              choices={choices}
              onPlayer={() => onChange({ view: "player", player: row.playerId })}
            />
          ))}
        </ol>
      )}
      <p class="otse-note">
        Numbers from{" "}
        <a href="https://github.com/nflverse/nflverse-data" rel="noreferrer">
          nflverse
        </a>{" "}
        (CC BY 4.0).
      </p>
    </section>
  );
}

function Row(props: {
  readonly row: SeasonRow;
  readonly choices: Choices;
  readonly onPlayer: () => void;
}): JSX.Element {
  const { row, choices, onPlayer } = props;
  const game = choices.per === "game";
  const age = choices.view === "player" && row.age !== null ? `age ${row.age}` : null;
  const year = choices.view === "season" ? null : row.year;
  const where = [year, age, row.team, `${row.games} games`];
  return (
    <li>
      <span class="otse-rank">{row.rank ?? "–"}</span>
      {/* No face for these ids: his letters, and his club's logo. */}
      <PlayerPic player={row} source="sleeper" />
      <span class="otse-who">
        {choices.view === "player" ? (
          <strong>{row.year}</strong>
        ) : (
          <button type="button" onClick={onPlayer}>
            {row.name}
          </button>
        )}
        <span class="otse-note">{where.filter((part) => part !== null).join(" · ")}</span>
        {row.line !== null && <span class="otse-note">{row.line}</span>}
      </span>
      <span class="otse-points">
        <strong>{(game ? row.perGame : row.points).toFixed(1)}</strong>
        <span class="otse-note">{game ? "a game" : "pts"}</span>
      </span>
    </li>
  );
}

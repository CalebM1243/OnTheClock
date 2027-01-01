/** One draft of a past year from its board to its end. */
import type { JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { PastYearBoard, PastYearSeason } from "../core/api.gen";
import { AgainButton, useHeadingOnNew } from "../site/AgainButton";
import { Problem } from "../site/Problem";
import { Locked } from "../site/SignInGate";
import { Skeleton } from "../site/Skeleton";
import { keepGoing, LAST, type Choices, type Going, type tabStore } from "./choices";
import { Draft } from "./Draft";
import { played } from "./rules";
import { End } from "./End";
import { loadBoard, playSeason, type Door, type Read } from "./load";
import { Season } from "./Season";

export interface RoomProps {
  readonly door: Door;
  readonly tab: ReturnType<typeof tabStore>;
  readonly choices: Choices;
  /** The same draft, gone on with after a reload. */
  readonly going: Going | null;
  readonly onLock: (wrong: boolean) => void;
  /** A new draft with the same settings: the year is told by now. */
  readonly onSameYear: (choices: Choices) => void;
  readonly onSetup: () => void;
}

/** Reads once, and again after "Try again"; `null` while it is on its way. */
function useRead<T>(
  read: (() => Promise<Read<T>>) | null,
  on: readonly unknown[],
): readonly [Read<T> | null, () => void] {
  const [found, setFound] = useState<Read<T> | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFound(null);
    if (read !== null)
      void read().then((got) => {
        if (live) setFound(got);
      });
    return () => {
      live = false;
    };
  }, [...on, attempt]);
  return [found, () => setAttempt(attempt + 1)];
}

/** What stands in for the board or the season until it is there. */
function Waiting(props: {
  readonly read: Exclude<Read<unknown>, { kind: "ok" }> | null;
  readonly year: number | null;
  readonly what: string;
  readonly onRetry: () => void;
  readonly onSetup: () => void;
  readonly onLock: (wrong: boolean) => void;
}): JSX.Element {
  const { read, year, onRetry } = props;
  if (read === null) {
    return (
      <>
        <p class="otpy-note" role="status">
          Getting {year ?? "your year"} ready. The first time can take ten seconds.
        </p>
        <Skeleton shape="rows" />
      </>
    );
  }
  if (read.kind === "needs-key") return <Locked wrongKey={read.wrongKey} onLock={props.onLock} />;
  if (read.kind === "problem")
    return <Problem page what={props.what} message={read.message} onRetry={onRetry} />;
  return (
    <section class="ots-card">
      <h2>{year ?? "That year"} can't be opened just now</h2>
      <p class="otpy-note">Try it again in a few minutes. The other years may well open.</p>
      <div class="otpy-buttons">
        <AgainButton what="past-year" onClick={onRetry} />
        <button type="button" class="ot-btn" onClick={props.onSetup}>
          Choose another year
        </button>
      </div>
    </section>
  );
}

export function Room(props: RoomProps): JSX.Element {
  const { door, choices, going } = props;
  const [through] = useState(() => going?.through ?? LAST);
  const [read, again] = useRead<PastYearBoard>(
    () => loadBoard(door, choices, going?.seed ?? null, through),
    [door.token],
  );
  if (read?.kind !== "ok")
    return <Waiting {...props} read={read} year={choices.year} what="that year" onRetry={again} />;
  return <Played {...props} board={read.found} through={through} />;
}

function Played(
  props: RoomProps & { readonly board: PastYearBoard; readonly through: number },
): JSX.Element {
  const { tab, board, through, choices, going } = props;
  const [picks, setPicks] = useState<readonly number[]>(going?.picks ?? []);
  /** The week on screen; `null`: still drafting. */
  const [week, setWeek] = useState<number | null>(going?.weeks ?? null);
  const taken = useMemo(
    () => played({ ...board, positions: board.players.map((p) => p.position) }, picks),
    [board, picks],
  );
  const mine = taken.filter((t) => t.seat === board.seat).map((t) => t.at);
  const playing = week !== null && mine.length === board.rounds;
  useEffect(() => {
    keepGoing(tab, {
      choices,
      seed: board.seed,
      through,
      picks: mine,
      weeks: playing ? week : null,
    });
  }, [picks, week]);
  const title = useRef<HTMLHeadingElement>(null);
  if (playing) return <Seasons {...props} mine={mine} week={week} onWeek={setWeek} />;
  return (
    <Draft
      board={board}
      taken={taken}
      title={title}
      onPick={(at) => setPicks([...mine, at])}
      onUndo={() => setPicks(mine.slice(0, -1))}
      onDone={() => setWeek(0)}
    />
  );
}

/** The season of the finished draft, up to its end. */
function Seasons(
  props: RoomProps & {
    readonly board: PastYearBoard;
    readonly mine: readonly number[];
    readonly week: number;
    readonly through: number;
    readonly onWeek: (week: number) => void;
  },
): JSX.Element {
  const { door, board, mine, week, choices, through } = props;
  const [read, again] = useRead<PastYearSeason>(
    () => playSeason(door, board, mine, through),
    [door.token],
  );
  const season = read?.kind === "ok" ? read.found : null;
  const title = useRef<HTMLHeadingElement>(null);
  // The button that was pressed is gone with its screen.
  useHeadingOnNew(season === null ? "wait" : week, title);
  if (read?.kind !== "ok")
    return <Waiting {...props} read={read} year={choices.year} what="the season" onRetry={again} />;
  if (week >= read.found.weeks.length) {
    return (
      <End
        board={board}
        season={read.found}
        title={title}
        onSameYear={() => props.onSameYear({ ...choices, year: read.found.year })}
        onAnotherYear={props.onSetup}
      />
    );
  }
  return (
    <Season
      board={board}
      season={read.found}
      at={week}
      title={title}
      onWeek={(next) => {
        props.onWeek(next);
        window.scrollTo?.({ top: 0 });
      }}
    />
  );
}

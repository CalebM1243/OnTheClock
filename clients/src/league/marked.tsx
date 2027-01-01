/**
 * The "Done" button on a job we can't see being done, the line it folds into with its Undo,
 * and the words that go with them (issue #1714). What is kept is in marked-done.ts. Outside a
 * `MarksContext` there is nothing to mark and nothing is drawn.
 */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext, useRef, useState } from "preact/hooks";

import type { LineupOut, WaiverAdvice } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { accountMark } from "../site/account-probe";
import { Icon } from "../site/Icon";
import { seenMark } from "./choice";
import type { Platform } from "./load";
import { CalmMark } from "./calm";
import { goalOf, holeMove, lineupMove, type Side } from "./move-row";
import { Tap } from "../player/Tap";
import type { RowPlayer } from "./PlayerRow";
import { changeMark, holeMark } from "./this-week";
import { addMark, dropMark, marksOf, type Shown, type Whose } from "./marked-done";

/** Who is looking at which league. */
export function whoseMarks(at: {
  readonly storage: TextStore;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}): Whose {
  const { storage, token, platform, leagueId } = at;
  const who = token !== "" ? seenMark(token) : accountMark();
  return { storage, who, platform, leagueId };
}

export interface Marks {
  readonly platform: Platform;
  readonly done: ReadonlySet<string>;
  readonly mark: (key: string, runs: number | null) => void;
  readonly undo: (key: string) => void;
  /** The button to focus once it is drawn: the one that stands where the tapped one stood. */
  readonly next: { current: string | null };
}

export const MarksContext = createContext<Marks | null>(null);

/** The marks of the league shown, `null` until its week is known. */
export function useMarks(whose: Whose | null, shown: Shown | null): Marks | null {
  const [, draw] = useState(0);
  const next = useRef<string | null>(null);
  if (whose === null || shown === null) return null;
  const again = (): void => draw((n) => n + 1);
  return {
    platform: whose.platform,
    done: marksOf(whose, shown),
    next,
    mark: (key, runs) => {
      next.current = `undo ${key}`;
      // A run that has passed is an old answer's: the mark must still take.
      addMark(whose, shown, key, runs !== null && runs > shown.now ? runs : null);
      again();
    },
    undo: (key) => {
      next.current = `done ${key}`;
      dropMark(whose, key);
      again();
    },
  };
}

/** The two answers of a league, as far as they are in. */
interface Answers {
  readonly lineup?: LineupOut | null;
  readonly advice?: WaiverAdvice | null;
}

/** The week they are about, and when the ESPN league was read. */
export function shownOf(platform: Platform, answers: Answers, now: number): Shown | null {
  const one = answers.lineup ?? answers.advice ?? null;
  if (one === null) return null;
  const read = platform === "espn" ? one.projectionsAt : null;
  return { week: one.week, read, now };
}

/** One league's page, or part of one, with its marks. */
export function MarkedLeague(props: {
  /** Without storage nothing can be marked. */
  readonly storage: TextStore | undefined;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly lineup?: LineupOut | null;
  readonly advice?: WaiverAdvice | null;
  readonly now: number;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { storage, platform } = props;
  const whose = storage === undefined ? null : whoseMarks({ ...props, storage });
  const marks = useMarks(whose, shownOf(platform, props, props.now));
  return <MarksContext.Provider value={marks}>{props.children}</MarksContext.Provider>;
}

/** Whether this league is known to start one defense, for the Waivers tab, which has no
 * lineup of its own: from the lineup answer this device kept. */
export const OneDefense = createContext(false);

/** We see Sleeper's lineups and free adds within a minute, but not its pending claims; an
 * ESPN league we see only when it is read again. */
export const canMark = (platform: Platform, claim: boolean): boolean =>
  platform === "espn" || (platform === "sleeper" && claim);

/** Whether this job is one the person marked done. */
export const isMarked = (
  marks: Marks,
  job: { readonly mark?: string; readonly claim?: boolean },
): boolean =>
  job.mark !== undefined && canMark(marks.platform, job.claim === true) && marks.done.has(job.mark);

/** "Marking a move as done doesn't stop its reminder.", where anything can be marked. */
export function MarkNote(props: {
  readonly jobs: readonly Parameters<typeof isMarked>[1][];
}): JSX.Element | null {
  const marks = useContext(MarksContext);
  const any = props.jobs.some(
    (job) => job.mark !== undefined && marks !== null && canMark(marks.platform, !!job.claim),
  );
  return any ? <p>{MARK_NOTE}</p> : null;
}

/** A ref that takes the focus for the button the last tap asked for. */
const focusIf =
  (marks: Marks, id: string) =>
  (button: HTMLButtonElement | null): void => {
    if (button === null || marks.next.current !== id) return;
    marks.next.current = null;
    button.focus({ preventScroll: true });
  };

export function DoneButton(props: {
  /** Which job, `undefined` for one that can't be marked. */
  readonly mark: string | undefined;
  /** The job in words: "Claim Ann". */
  readonly what: string;
  readonly claim?: boolean;
  /** When the claim runs (ms). */
  readonly runs?: number | undefined;
}): JSX.Element | null {
  const marks = useContext(MarksContext);
  const { mark, claim = false } = props;
  if (marks === null || mark === undefined || !canMark(marks.platform, claim)) return null;
  // An ESPN mark ends with the next read of the league, whenever a claim would run.
  const runs = marks.platform === "sleeper" ? (props.runs ?? null) : null;
  return (
    <div class="otl-donebar">
      <button
        type="button"
        ref={focusIf(marks, `done ${mark}`)}
        class="ot-btn otl-done"
        aria-label={`Done: ${props.what}`}
        onClick={() => marks.mark(mark, runs)}
      >
        <span>
          <Icon name="check" size={16} />
        </span>
      </button>
    </div>
  );
}

export const markedJob = (mark: string, side: Side): MarkedJob => ({
  mark,
  what: side.text,
  player: side.player,
});

/** A lineup answer without the changes marked done, and those, to list apart. A marked
 * hole or change no longer counts; the chance and the points stay as the server sent them. */
export function useUnmarked(all: LineupOut): {
  readonly lineup: LineupOut;
  readonly marked: readonly MarkedJob[];
} {
  const marks = useContext(MarksContext);
  const isDone = (mark: string | undefined): boolean =>
    marks !== null && mark !== undefined && isMarked(marks, { mark });
  const holes = all.holes.filter((hole) => isDone(holeMark(hole)));
  const changes = all.changes.filter((swap) => isDone(changeMark(swap)));
  if (holes.length === 0 && changes.length === 0) return { lineup: all, marked: [] };
  const goal = goalOf(all);
  return {
    lineup: {
      ...all,
      holes: all.holes.filter((hole) => !holes.includes(hole)),
      changes: all.changes.filter((swap) => !changes.includes(swap)),
    },
    marked: [
      ...holes.map((hole) => markedJob(holeMark(hole) as string, holeMove(hole, goal).first)),
      ...changes.map((swap) => markedJob(changeMark(swap), lineupMove(swap, goal).first)),
    ],
  };
}

export interface MarkedJob {
  readonly mark: string;
  readonly what: string;
  /** Whose picture stands beside it; null for a spot with nobody in it. */
  readonly player: RowPlayer | null;
}

/** One marked job: his picture stays, a check says it took, and Undo is the quiet way back.
 * It arrives softly right after the tap, never on opening the page. */
function DoneLine(props: { readonly job: MarkedJob; readonly marks: Marks }): JSX.Element {
  const { job, marks } = props;
  const [fresh] = useState(() => marks.next.current === `undo ${job.mark}`);
  return (
    <li class="ot-taps" data-fresh={fresh}>
      {job.player !== null && <Tap player={job.player} />}
      <span class="otl-marked-words">
        <b>{job.what}</b>{" "}
        <small>
          <Icon name="check" size={16} /> Marked done
        </small>
      </span>{" "}
      <button
        type="button"
        ref={focusIf(marks, `undo ${job.mark}`)}
        class="ot-btn otl-undo"
        aria-label={`Undo: ${job.what}`}
        onClick={() => marks.undo(job.mark)}
      >
        Undo
      </button>
    </li>
  );
}

/** What was marked, one line each, at the end of its list. */
export function DoneLines(props: { readonly jobs: readonly MarkedJob[] }): JSX.Element | null {
  const marks = useContext(MarksContext);
  if (marks === null || props.jobs.length === 0) return null;
  return (
    <ul class="otl-marked">
      {props.jobs.map((job) => (
        <DoneLine key={job.mark} job={job} marks={marks} />
      ))}
    </ul>
  );
}

const LEFT_NOTHING = "Nothing left to do.";
export const allMarkedText = (n: number): string => `${LEFT_NOTHING} ${n} marked done.`;

/** Every job of the week is marked: the page says so as large as it said what to do. */
export function AllMarked(props: { readonly count: number }): JSX.Element {
  return (
    <div class="otl-alldone">
      <CalmMark />
      <p>
        <strong>{LEFT_NOTHING}</strong> <span>{props.count} marked done.</span>
      </p>
    </div>
  );
}

export const MARK_NOTE = "Marking a move as done doesn't stop its reminder.";

/** One round: questions, a look at what moved after each ten, and the end. */
import type { JSX, RefObject } from "preact";
import { useMemo, useRef, useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import type { NoteActions } from "../board/views";
import type { PastPlace } from "../player/EarlierSeasons";
import { useHeadingOnNew } from "../site/AgainButton";
import { Bar } from "./Bar";
import { Question } from "./Question";
import { movedWords, Moves } from "./Moves";
import { Save } from "./Save";
import { changes, replay, type Answer } from "./model";
import type { Progress } from "./progress";
import { usePoints } from "./use-points";

const EVERY = 10;

interface Props {
  readonly progress: Progress;
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly notes: NoteActions;
  readonly place: PastPlace;
  readonly onProgress: (progress: Progress) => void;
  readonly onSaved: () => void;
  readonly onStartOver: () => void;
}

function Checkpoint(props: {
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly before: readonly string[];
  readonly after: readonly string[];
  readonly reached: number;
  readonly onGo: () => void;
  readonly onDone: () => void;
  readonly title: RefObject<HTMLHeadingElement | null>;
}): JSX.Element {
  const moved = changes(props.before, props.after);
  return (
    <section class="ott-ask" aria-labelledby="ott-check">
      <h2 id="ott-check" ref={props.title}>
        {movedWords(moved.length)}
      </h2>
      <p class="ot-sr" role="status">
        {movedWords(moved.length)}
      </p>
      <Bar reached={props.reached} total={props.after.length} />
      <Moves order={props.after} moved={moved} players={props.players} />
      <div class="ott-row">
        <button type="button" class="ott-main" onClick={props.onGo}>
          Keep going
        </button>
        <button type="button" class="ot-btn" onClick={props.onDone}>
          Finish here
        </button>
      </div>
    </section>
  );
}

function End(
  props: Props & {
    readonly list: readonly string[];
    readonly more: boolean;
    readonly onMore: () => void;
    readonly onUndo: () => void;
    readonly title: RefObject<HTMLHeadingElement | null>;
  },
): JSX.Element {
  const { progress, list } = props;
  const moved = changes(progress.start, list);
  return (
    <section class="ott-ask" aria-labelledby="ott-end">
      <h2 id="ott-end" ref={props.title}>
        Your new order
      </h2>
      <p>{movedWords(moved.length)}.</p>
      <div class="ott-keepsave">
        <Save notes={props.notes} start={progress.start} sorted={list} onSaved={props.onSaved} />
      </div>
      <Moves order={list} moved={moved} players={props.players} all />
      <div class="ott-row">
        {props.more && (
          <button type="button" class="ot-btn" onClick={props.onMore}>
            Keep going
          </button>
        )}
        <button
          type="button"
          class="ot-btn"
          disabled={progress.answers.length === 0}
          onClick={props.onUndo}
        >
          Undo last answer
        </button>
        <button type="button" class="ot-btn" onClick={props.onStartOver}>
          Start over
        </button>
      </div>
    </section>
  );
}

export function Round(props: Props): JSX.Element {
  const { progress, players, onProgress } = props;
  const { start, answers } = progress;
  const { list, next, reached } = useMemo(() => replay(start, answers), [start, answers]);
  /** How many answers the last look at the changes took in. */
  const [seen, setSeen] = useState(answers.length);
  const [done, setDone] = useState(false);
  const points = usePoints(props.place, next === null ? [] : [next.upper, next.lower]);
  const undo = (): void => {
    onProgress({ ...progress, answers: answers.slice(0, -1) });
    setSeen((was) => Math.min(was, answers.length - 1));
    setDone(false);
  };
  const title = useRef<HTMLHeadingElement>(null);
  const view = done || next === null ? "end" : answers.length - seen >= EVERY ? "check" : "ask";
  // Each of the three takes the last one's buttons away.
  useHeadingOnNew(view, title);
  if (view === "end" || next === null) {
    return (
      <End
        {...props}
        list={list}
        more={next !== null}
        onMore={() => setDone(false)}
        onUndo={undo}
        title={title}
      />
    );
  }
  if (view === "check") {
    return (
      <Checkpoint
        players={players}
        before={replay(start, answers.slice(0, seen)).list}
        after={list}
        reached={reached}
        onGo={() => setSeen(answers.length)}
        onDone={() => setDone(true)}
        title={title}
      />
    );
  }
  const answer = (given: Answer): void => onProgress({ ...progress, answers: [...answers, given] });
  return (
    <Question
      pair={next}
      players={players}
      points={points}
      answered={answers.length}
      reached={reached}
      total={list.length}
      onAnswer={answer}
      onUndo={undo}
      onDone={() => setDone(true)}
      title={title}
    />
  );
}

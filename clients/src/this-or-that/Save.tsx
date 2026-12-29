/**
 * "Save as my list": the players asked about go on "My list" and it takes their order.
 * Saving over a list says so first, and Undo takes it back.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { listNow, planPaste } from "../board/rankings-text";
import { undoAdded, type Added } from "../board/undo-list";
import type { NoteActions } from "../board/views";
import { merged } from "./model";

const UNREAD = "Your list couldn't be read just now, so nothing was saved. Try again in a moment.";

type Phase =
  | { readonly kind: "ready" }
  | { readonly kind: "asking"; readonly had: number }
  | { readonly kind: "busy"; readonly words: string }
  | { readonly kind: "saved"; readonly added: Added; readonly over: number }
  | { readonly kind: "undone" };

interface Round {
  readonly start: readonly string[];
  readonly sorted: readonly string[];
}

async function current(notes: NoteActions) {
  const all = await notes.readAll();
  const order = notes.listOrder?.players;
  return all === null || !order ? null : { all, order, mine: listNow(all, order) };
}

function useSave(notes: NoteActions, round: Round, onSaved: () => void) {
  const [phase, setPhase] = useState<Phase>({ kind: "ready" });
  const [problem, setProblem] = useState("");

  const write = async (): Promise<void> => {
    setProblem("");
    const read = await current(notes);
    if (read === null) return void setProblem(UNREAD);
    const plan = planPaste(round.sorted, read.all, read.order, "replace");
    const starred: string[] = [];
    for (const note of plan.star) {
      setPhase({ kind: "busy", words: `Saving ${starred.length + 1} of ${plan.star.length}…` });
      const result = await notes.restore([note]);
      if (result.failed !== null) {
        setProblem(`Not all of it was saved: ${result.failed} Save again to finish.`);
        return void setPhase({ kind: "ready" });
      }
      starred.push(note.playerId);
    }
    const listed = new Set([...read.mine, ...starred]);
    notes.listOrder?.set(
      merged(read.mine, round.start, round.sorted).filter((id) => listed.has(id)),
    );
    onSaved();
    setPhase({ kind: "saved", added: { starred, before: read.order }, over: plan.over });
  };

  const save = async (): Promise<void> => {
    setProblem("");
    const read = await current(notes);
    if (read === null) return void setProblem(UNREAD);
    if (read.mine.length > 0) return void setPhase({ kind: "asking", had: read.mine.length });
    await write();
  };

  const undo = async (added: Added): Promise<void> => {
    setPhase({ kind: "busy", words: "Undoing…" });
    const failed = await undoAdded(notes, added);
    setProblem(failed ?? "");
    setPhase(failed === null ? { kind: "undone" } : { kind: "saved", added, over: 0 });
  };
  return { phase, problem, save, write, undo, cancel: () => setPhase({ kind: "ready" }) };
}

function Saved(props: { readonly over: number; readonly onUndo: () => void }): JSX.Element {
  return (
    <>
      <p role="status">
        Saved as your list. <a href="/app/board/#my-list">See it on the Board</a>.
      </p>
      {props.over > 0 && (
        <p>{`${props.over} players didn't fit: your notes can't hold any more.`}</p>
      )}
      <button type="button" class="ot-btn" onClick={props.onUndo}>
        Undo
      </button>
    </>
  );
}

export function Save(props: {
  readonly notes: NoteActions;
  readonly start: readonly string[];
  readonly sorted: readonly string[];
  readonly onSaved: () => void;
}): JSX.Element {
  const { phase, problem, save, write, undo, cancel } = useSave(props.notes, props, props.onSaved);
  return (
    <div class="ott-save">
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
      {props.notes.listOrder?.saveFailed === true && (
        <p class="otd-problem" role="alert">
          Your order wasn't saved.{" "}
          <button type="button" class="ot-btn" onClick={props.notes.listOrder.retry}>
            Try again
          </button>
        </p>
      )}
      {phase.kind === "ready" && (
        <button type="button" class="ott-main" onClick={() => void save()}>
          Save as my list
        </button>
      )}
      {phase.kind === "asking" && (
        <>
          <p role="status">
            {`You already have ${phase.had} on your list. Saving changes its order and adds anyone new.`}
          </p>
          <div class="ott-row">
            <button type="button" class="ott-main" onClick={() => void write()}>
              Save over it
            </button>
            <button type="button" class="ot-btn" onClick={cancel}>
              Keep it as it is
            </button>
          </div>
        </>
      )}
      {phase.kind === "busy" && <p role="status">{phase.words}</p>}
      {phase.kind === "saved" && <Saved over={phase.over} onUndo={() => void undo(phase.added)} />}
      {phase.kind === "undone" && <p role="status">Undone. Your list is as it was.</p>}
    </div>
  );
}

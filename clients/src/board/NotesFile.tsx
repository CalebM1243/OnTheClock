/**
 * "Save my notes to a file" and "Load notes from a file", on the My notes tab. The one
 * thing on the server's disk that can't be made again in minutes is what a person typed
 * by hand, so it can be kept elsewhere. Loading says what it will do first.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import { canShareFile, downloadFile, shareFile } from "../share/hand-over";
import {
  MAX_FILE_BYTES,
  notesFileName,
  notesFileText,
  orderToLoad,
  parseNotesFile,
  planLoad,
  planText,
  TOO_BIG,
  type Plan,
} from "./notes-file";
import { PasteButton, PastedLine } from "./paste-host";
import type { NoteActions } from "./views";

/** Hand the file to the browser: the share sheet where there is one (an iPhone's Files),
 * otherwise a download. Says what happened: a closed share sheet saved nothing, and after
 * a share the page can't know where the person put the file. */
async function offerFile(name: string, text: string): Promise<"shared" | "closed" | "downloaded"> {
  const file = new File([text], name, { type: "application/json" });
  if (canShareFile(file)) {
    try {
      return await shareFile(file, name);
    } catch {
      // anything else than a closed sheet: fall through to a plain download
    }
  }
  downloadFile(file);
  return "downloaded";
}

const SAVED_TEXT = {
  downloaded: "Your notes were saved to a file.",
  shared: "Your notes file was handed over. Check that it is where you put it.",
  closed: "Not saved.",
};

const UNREAD =
  "Your saved notes couldn't be read just now, so nothing was done. Try again in a moment.";

type State =
  | { readonly kind: "idle" }
  | { readonly kind: "message"; readonly text: string }
  | {
      readonly kind: "confirm";
      readonly plan: Plan;
      readonly order: readonly string[] | null;
      readonly text: string;
    }
  | { readonly kind: "working" }
  | { readonly kind: "waiting" };

/** What the person is asked to confirm; empty when the file would change nothing. */
function askText(plan: Plan, order: readonly string[] | null): string {
  const notes = planText(plan);
  if (order === null || plan.tooMany) return notes;
  if (notes === "") return "Loading will set the order of My list.";
  return `${notes} It will also set the order of My list.`;
}

function useFileActions(board: BoardOut, notes: NoteActions) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const names = new Map(board.players.map((p) => [p.playerId, p.name]));

  const save = async (): Promise<void> => {
    const all = await notes.readAll();
    if (all === null) {
      setState({ kind: "message", text: UNREAD });
      return;
    }
    if (all.size === 0) {
      setState({ kind: "message", text: "You have no notes to save yet." });
      return;
    }
    const at = new Date();
    const order = notes.listOrder?.players ?? [];
    const text = notesFileText(all.values(), (id) => names.get(id), at, order);
    const how = await offerFile(notesFileName(at), text);
    setState({ kind: "message", text: SAVED_TEXT[how] });
  };

  const read = async (file: File | undefined): Promise<void> => {
    if (file === undefined) return;
    const parsed = file.size > MAX_FILE_BYTES ? TOO_BIG : parseNotesFile(await file.text());
    if (parsed.kind === "bad") {
      setState({ kind: "message", text: parsed.message });
      return;
    }
    if (parsed.notes.length === 0 && parsed.order === undefined) {
      setState({ kind: "message", text: "This file has no notes in it." });
      return;
    }
    const all = await notes.readAll();
    if (all === null) {
      setState({ kind: "message", text: UNREAD });
      return;
    }
    const plan = planLoad(all, parsed.notes);
    const now = notes.listOrder?.players;
    const order = now ? orderToLoad(now, parsed.order ?? []) : null;
    const text = askText(plan, order);
    if (text === "")
      return void setState({
        kind: "message",
        text: "Everything in this file is already in your notes.",
      });
    if (plan.tooMany) return void setState({ kind: "message", text });
    setState({ kind: "confirm", plan, order, text });
  };

  const apply = async (plan: Plan, order: readonly string[] | null): Promise<void> => {
    setState({ kind: "working" });
    const list = [...plan.add, ...plan.change];
    const result = await notes.restore(list, () => setState({ kind: "waiting" }));
    // After the notes: a tag changed by the file can take a player's old place away.
    if (result.failed === null && order !== null) notes.listOrder?.set(order);
    const text =
      result.failed === null
        ? `Loaded ${list.length} ${list.length === 1 ? "note" : "notes"}.`
        : `Loaded ${result.done} of ${list.length} notes, then stopped: ${result.failed} Load the same file again to finish.`;
    setState({ kind: "message", text });
  };
  return { state, setState, save, read, apply };
}

export function NotesFile(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
}): JSX.Element {
  const { state, setState, save, read, apply } = useFileActions(props.board, props.notes);
  const input = useRef<HTMLInputElement>(null);
  const loadButton = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);
  // After the question is answered, the focus goes back to the button that asked it.
  useEffect(() => {
    if (refocus.current && (state.kind === "idle" || state.kind === "message")) {
      refocus.current = false;
      loadButton.current?.focus();
    }
  });
  const finish = (plan: Plan, order: readonly string[] | null): void => {
    refocus.current = true;
    void apply(plan, order);
  };

  return (
    <div class="otb-file">
      <div class="otb-editor-buttons">
        {props.notes.byId.size > 0 && (
          <button type="button" class="otb-quiet" onClick={() => void save()}>
            Save my notes to a file
          </button>
        )}
        <button
          ref={loadButton}
          type="button"
          class="otb-quiet"
          disabled={state.kind === "working" || state.kind === "waiting"}
          onClick={() => input.current?.click()}
        >
          Load notes from a file
        </button>
        <PasteButton />
        <input
          ref={input}
          type="file"
          accept=".json,application/json"
          class="otb-file-input"
          aria-label="Notes file"
          tabIndex={-1}
          onChange={(event) => {
            const picker = event.currentTarget;
            const chosen = picker.files?.[0];
            picker.value = "";
            void read(chosen);
          }}
        />
      </div>
      <PastedLine notes={props.notes} />
      <Status
        state={state}
        onLoad={finish}
        onCancel={() => {
          refocus.current = true;
          setState({ kind: "idle" });
        }}
      />
    </div>
  );
}

function Status(props: {
  readonly state: State;
  readonly onLoad: (plan: Plan, order: readonly string[] | null) => void;
  readonly onCancel: () => void;
}): JSX.Element | null {
  const { state } = props;
  const group = useRef<HTMLDivElement>(null);
  const asking = state.kind === "confirm";
  // The question takes the focus when it opens, so a screen reader reads it out.
  useEffect(() => {
    if (asking) group.current?.focus();
  }, [asking]);
  if (state.kind === "idle") return null;
  if (state.kind === "confirm")
    return (
      <div
        ref={group}
        role="group"
        aria-label="Load these notes?"
        tabIndex={-1}
        class="otb-file-confirm"
      >
        <p>{state.text}</p>
        <div class="otb-editor-buttons">
          <button type="button" onClick={() => props.onLoad(state.plan, state.order)}>
            Load them
          </button>
          <button type="button" class="otb-quiet" onClick={props.onCancel}>
            Cancel
          </button>
        </div>
      </div>
    );
  return (
    <p role="status" class="otb-empty">
      {state.kind === "working" && "Loading your notes…"}
      {state.kind === "waiting" && "We're busy right now. Going on in a minute…"}
      {state.kind === "message" && state.text}
    </p>
  );
}

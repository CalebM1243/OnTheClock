/**
 * "Save my notes to a file" and "Load notes from a file", on the My notes tab. The one
 * thing on the server's disk that can't be made again in minutes is what a person typed
 * by hand, so it can be kept elsewhere. Loading says what it will do first.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import {
  MAX_FILE_BYTES,
  notesFileName,
  notesFileText,
  parseNotesFile,
  planLoad,
  planText,
  TOO_BIG,
  type Plan,
} from "./notes-file";
import type { NoteActions } from "./views";

/** Hand the file to the browser: the share sheet where there is one (an iPhone's Files),
 * otherwise a download. Returns false when the person closed the share sheet. */
async function offerFile(name: string, text: string): Promise<boolean> {
  const file = new File([text], name, { type: "application/json" });
  const nav = navigator as Navigator & {
    canShare?: (data: { files: File[] }) => boolean;
    share?: (data: { files: File[]; title: string }) => Promise<void>;
  };
  if (nav.share !== undefined && nav.canShare?.({ files: [file] })) {
    try {
      await nav.share({ files: [file], title: name });
      return true;
    } catch (error) {
      if ((error as { name?: string }).name === "AbortError") return false; // they closed it
      // anything else: fall through to a plain download
    }
  }
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return true;
}

const UNREAD =
  "Your saved notes could not be read just now, so nothing was done. Try again in a moment.";

type State =
  | { readonly kind: "idle" }
  | { readonly kind: "message"; readonly text: string }
  | { readonly kind: "confirm"; readonly plan: Plan; readonly text: string }
  | { readonly kind: "working" };

function useFileActions(board: BoardOut, notes: NoteActions) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const names = new Map(board.players.map((p) => [p.playerId, p.name]));

  const save = async (): Promise<void> => {
    const all = await notes.readAll();
    if (all === null) {
      setState({ kind: "message", text: UNREAD });
      return;
    }
    const at = new Date();
    const text = notesFileText(all.values(), (id) => names.get(id), at);
    const kept = await offerFile(notesFileName(at), text);
    setState({
      kind: "message",
      text: kept
        ? "Your notes were saved to a file."
        : "The share sheet was closed. Nothing was saved.",
    });
  };

  const read = async (file: File | undefined): Promise<void> => {
    if (file === undefined) return;
    const parsed = file.size > MAX_FILE_BYTES ? TOO_BIG : parseNotesFile(await file.text());
    if (parsed.kind === "bad") {
      setState({ kind: "message", text: parsed.message });
      return;
    }
    const all = await notes.readAll();
    if (all === null) {
      setState({ kind: "message", text: UNREAD });
      return;
    }
    const plan = planLoad(all, parsed.notes);
    const text = planText(plan);
    if (text === "")
      return void setState({
        kind: "message",
        text: "Everything in this file is already in your notes.",
      });
    if (plan.tooMany) return void setState({ kind: "message", text });
    setState({ kind: "confirm", plan, text });
  };

  const apply = async (plan: Plan): Promise<void> => {
    setState({ kind: "working" });
    const list = [...plan.add, ...plan.change];
    const result = await notes.restore(list);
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

  return (
    <div class="otb-file">
      <div class="otb-editor-buttons">
        <button type="button" class="otb-quiet" onClick={() => void save()}>
          Save my notes to a file
        </button>
        <button
          type="button"
          class="otb-quiet"
          disabled={state.kind === "working"}
          onClick={() => input.current?.click()}
        >
          Load notes from a file
        </button>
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
      <Status
        state={state}
        onLoad={(plan) => void apply(plan)}
        onCancel={() => setState({ kind: "idle" })}
      />
    </div>
  );
}

function Status(props: {
  readonly state: State;
  readonly onLoad: (plan: Plan) => void;
  readonly onCancel: () => void;
}): JSX.Element | null {
  const { state } = props;
  if (state.kind === "idle") return null;
  if (state.kind === "confirm")
    return (
      <div role="group" aria-label="Load these notes?" class="otb-file-confirm">
        <p>{state.text}</p>
        <div class="otb-editor-buttons">
          <button type="button" onClick={() => props.onLoad(state.plan)}>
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
      {state.kind === "working" ? "Loading your notes…" : state.text}
    </p>
  );
}

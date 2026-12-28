/**
 * The sheet that takes a person's own rankings (issue #2069): paste or choose a file, look
 * over what was found, save. Nothing leaves the page until Save, and then only our player
 * ids are sent; no line of the text goes to the server or into an error.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import type { TabHistory } from "../league/tab-history";
import { MAX_NOTES } from "./notes-file";
import { STAR_TAG } from "../core/my-list";
import {
  fileProblem,
  listNow,
  matchRankings,
  MAX_PASTE_BYTES,
  planPaste,
  readRankings,
  type Matched,
  type PasteNote,
  type PastePlan,
} from "./rankings-text";
import { PlayerChoices, PlayerSearch, Sheet } from "./Sheet";
import type { NoteActions } from "./views";

export interface PasteRankingsProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly from: HTMLElement | null;
  readonly onClose: () => void;
  readonly tabHistory?: TabHistory | undefined;
}

/** Saves sent at a time. */
const AT_ONCE = 4;
/** The first names of the preview, and the most unplaced lines it asks about. */
const SHOWN = 8;
const ASKED = 25;

const UNREAD = "Your list couldn't be read just now, so nothing was saved. Try again in a moment.";

const count = (n: number, one: string): string => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What one paste is saving, and how far it has got. */
interface Job {
  readonly plan: PastePlan;
  readonly done: ReadonlySet<string>;
  readonly before: readonly string[];
  /** How many players it puts on the list. */
  readonly count: number;
}

type Saving =
  | { readonly kind: "idle" }
  | { readonly kind: "saving"; readonly done: number; readonly of: number; readonly busy: boolean }
  | { readonly kind: "stopped"; readonly job: Job; readonly why: string };

/** What one paste did, as far as taking it back needs. */
interface Taken {
  readonly starred: readonly string[];
  /** My list's order before it. */
  readonly before: readonly string[];
  readonly count: number;
}

/** Take back the stars a paste gave, leaving every note's words, and restore the order. It
 * runs long after the sheet closed, so it reads through the notes as they were then: the
 * reads and saves are the page's own and stay good. */
async function undoPaste(notes: NoteActions, paste: Taken): Promise<string> {
  const all = await notes.readAll();
  if (all === null) return "Your notes couldn't be read, so nothing was undone. Try again.";
  const back = paste.starred.flatMap((playerId) => {
    const note = all.get(playerId);
    return note?.tag === STAR_TAG ? [{ playerId, tag: null, note: note.note }] : [];
  });
  const result = await notes.restore(back);
  if (result.failed !== null) return `Only part of it was undone: ${result.failed} Try again.`;
  notes.listOrder?.set(paste.before);
  notes.setPasted?.(null);
  return "Undone.";
}

/** Sends the stars a few at once; stops after the first that fails, with why. */
async function sendStars(
  notes: NoteActions,
  stars: readonly PasteNote[],
  onSaved: (playerId: string) => void,
  onWait: () => void,
): Promise<string | null> {
  const left = [...stars];
  let failed: string | null = null;
  const one = async (): Promise<void> => {
    for (let next = left.shift(); next && failed === null; next = left.shift()) {
      const result = await notes.restore([next], onWait);
      if (result.failed === null) onSaved(next.playerId);
      else failed = result.failed;
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, one));
  return failed;
}

function useSaving(notes: NoteActions, onSaved: () => void) {
  const [state, setState] = useState<Saving>({ kind: "idle" });
  const [problem, setProblem] = useState("");

  const run = async (job: Job): Promise<void> => {
    const done = new Set(job.done);
    const stars = job.plan.star.filter((n) => !done.has(n.playerId));
    const show = (busy: boolean): void =>
      setState({ kind: "saving", done: done.size, of: job.plan.star.length, busy });
    show(false);
    const why = await sendStars(
      notes,
      stars,
      (id) => {
        done.add(id);
        show(false);
      },
      () => show(true),
    );
    // What was starred can be undone, however far the save got.
    const taken = { starred: [...done], before: job.before, count: job.count };
    notes.setPasted?.({ count: job.count, undo: () => undoPaste(notes, taken) });
    if (why !== null) {
      setState({ kind: "stopped", job: { ...job, done }, why });
      return;
    }
    notes.listOrder?.set(job.plan.order);
    onSaved();
  };

  const save = async (found: readonly string[], how: "replace" | "after"): Promise<void> => {
    setProblem("");
    setState({ kind: "saving", done: 0, of: 0, busy: false });
    const all = await notes.readAll();
    const before = notes.listOrder?.players;
    if (all === null || !before) {
      setState({ kind: "idle" });
      setProblem(UNREAD);
      return;
    }
    const plan = planPaste(found, all, before, how);
    const count = new Set(found).size - plan.tagged - plan.over;
    await run({ plan, done: new Set(), before, count });
  };
  return { state, problem, save, retry: (job: Job) => void run(job) };
}

/** The first step: the text, typed, pasted or from a file. */
function Paste(props: {
  readonly onRead: (matched: readonly Matched[]) => void;
  readonly board: BoardOut;
}) {
  const [text, setText] = useState("");
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const read = (from: string, size: number): void => {
    const wrong = fileProblem(size, from);
    const lines = wrong === null ? readRankings(from) : [];
    if (wrong !== null) setProblem(wrong);
    else if (lines.length === 0) setProblem("No players were found in that.");
    else props.onRead(matchRankings(lines, props.board.players));
  };
  const readFile = async (file: File | undefined): Promise<void> => {
    if (file === undefined) return;
    // Its size is looked at before a byte of it is read.
    read(file.size > MAX_PASTE_BYTES ? "" : await file.text(), file.size);
  };
  return (
    <>
      <label for="otb-paste-text">Your rankings, one player a line, best first</label>
      <textarea
        id="otb-paste-text"
        rows={8}
        spellcheck={false}
        value={text}
        onInput={(event) => setText(event.currentTarget.value)}
      />
      <p class="otb-paste-small">
        This only sets the order you see on My list. No advice number changes.
      </p>
      <div class="otb-paste-buttons">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={text.trim() === ""}
          onClick={() => read(text, new Blob([text]).size)}
        >
          Find the players
        </button>
        <button type="button" class="ot-btn" onClick={() => input.current?.click()}>
          Choose a .csv or .txt file
        </button>
        <input
          ref={input}
          type="file"
          accept=".csv,.txt,text/csv,text/plain"
          class="otb-file-input"
          aria-label="Rankings file"
          tabIndex={-1}
          onChange={(event) => {
            const picker = event.currentTarget;
            const chosen = picker.files?.[0];
            picker.value = "";
            void readFile(chosen);
          }}
        />
      </div>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}

/** The lines that name nobody for certain: the person chooses, or leaves them out. */
function Unplaced(props: {
  readonly matched: readonly Matched[];
  readonly board: BoardOut;
  readonly onChange: (at: number, playerId: string) => void;
}): JSX.Element | null {
  const [out, setOut] = useState<ReadonlySet<number>>(new Set());
  const open = props.matched.flatMap((m, at) =>
    m.playerId === null && !out.has(at) ? [{ ...m, at }] : [],
  );
  if (open.length === 0) return null;
  const taken = new Set(props.matched.flatMap((m) => m.playerId ?? []));
  return (
    <>
      <h3>Couldn't place {count(open.length, "line")}</h3>
      <ul class="otb-unplaced">
        {open.slice(0, ASKED).map(({ at, line, maybe }) => (
          <li key={at}>
            <p class="otb-paste-line">{line.line}</p>
            <PlayerChoices
              players={maybe.filter((p) => !taken.has(p.playerId))}
              name={`Who is ${line.name}?`}
              onPick={(id) => props.onChange(at, id)}
            />
            <PlayerSearch
              id={`otb-paste-find-${at}`}
              players={props.board.players}
              taken={taken}
              label={`Find ${line.name}`}
              onPick={(id) => props.onChange(at, id)}
              other="Leave out"
              onOther={() => setOut(new Set(out).add(at))}
            />
          </li>
        ))}
      </ul>
      {open.length > ASKED && (
        <p class="otb-paste-small">{open.length - ASKED} more are left out.</p>
      )}
    </>
  );
}

/** What saving would leave out, said before it happens. */
function LeftOut({ plan }: { readonly plan: PastePlan }): JSX.Element {
  return (
    <>
      {plan.over > 0 && (
        <p class="otd-problem">
          An account holds notes on {MAX_NOTES} players. The first ones fit; {plan.over} at the end
          don't.
        </p>
      )}
      {plan.tagged > 0 && (
        <p class="otb-paste-small">
          {count(plan.tagged, "player")} you tagged Avoid or My bargain stay
          {plan.tagged === 1 ? "s" : ""} as tagged, off My list.
        </p>
      )}
    </>
  );
}

function Preview(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly matched: readonly Matched[];
  readonly onChange: (at: number, playerId: string) => void;
  readonly onBack: () => void;
  readonly onSave: (found: readonly string[], how: "replace" | "after") => void;
}): JSX.Element {
  const [how, setHow] = useState<"replace" | "after">("replace");
  const found = [...new Set(props.matched.flatMap((m) => m.playerId ?? []))];
  const names = new Map(props.board.players.map((p) => [p.playerId, p.name]));
  const order = props.notes.listOrder?.players ?? [];
  const plan = planPaste(found, props.notes.byId, order, how);
  const has = listNow(props.notes.byId, order).length > 0;
  return (
    <>
      <p class="otb-paste-found" role="status">
        {found.length} of {count(props.matched.length, "player")} found
      </p>
      <ol class="otb-paste-first">
        {found.slice(0, SHOWN).map((id) => (
          <li key={id}>{names.get(id)}</li>
        ))}
      </ol>
      {found.length > SHOWN && <p class="otb-paste-small">and {found.length - SHOWN} more</p>}
      <Unplaced matched={props.matched} board={props.board} onChange={props.onChange} />
      {has && (
        <fieldset>
          <legend>My list already has players</legend>
          {(["replace", "after"] as const).map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="otb-paste-how"
                checked={how === value}
                onChange={() => setHow(value)}
              />
              {value === "replace" ? "Replace my order" : "Add after my list"}
            </label>
          ))}
        </fieldset>
      )}
      <LeftOut plan={plan} />
      <div class="otb-paste-buttons">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={found.length === 0}
          onClick={() => props.onSave(found, how)}
        >
          Save
        </button>
        <button type="button" class="ot-btn" onClick={props.onBack}>
          Back to the text
        </button>
      </div>
    </>
  );
}

function Progress(props: {
  readonly state: Exclude<Saving, { kind: "idle" }>;
  readonly onRetry: (job: Job) => void;
}): JSX.Element {
  const { state } = props;
  if (state.kind === "saving")
    return (
      <p role="status">
        {state.busy
          ? "We're busy right now. Going on in a minute…"
          : `Saving… ${state.done} of ${state.of} stars saved.`}
      </p>
    );
  const { job, why } = state;
  return (
    <>
      <p class="otd-problem" role="alert">
        Stopped after {job.done.size} of {job.plan.star.length}: {why} Your order isn't changed yet.
      </p>
      <div class="otb-paste-buttons">
        <button type="button" class="ot-btn" data-kind="primary" onClick={() => props.onRetry(job)}>
          Try again
        </button>
      </div>
    </>
  );
}

function Steps({ board, notes, onDone }: PasteRankingsProps & { readonly onDone: () => void }) {
  const [matched, setMatched] = useState<readonly Matched[] | null>(null);
  const { state, problem, save, retry } = useSaving(notes, onDone);
  if (state.kind !== "idle") return <Progress state={state} onRetry={retry} />;
  if (matched === null) return <Paste board={board} onRead={setMatched} />;
  const change = (at: number, playerId: string): void =>
    setMatched(matched.map((m, i) => (i === at ? { ...m, playerId } : m)));
  return (
    <>
      <Preview
        board={board}
        notes={notes}
        matched={matched}
        onChange={change}
        onBack={() => setMatched(null)}
        onSave={(found, how) => void save(found, how)}
      />
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}

export function PasteRankings(props: PasteRankingsProps): JSX.Element {
  const [done, setDone] = useState(false);
  return (
    <Sheet
      title="Paste your own rankings"
      name="otb-paste"
      css={PASTE_CSS}
      from={props.from}
      onClose={props.onClose}
      stale={done}
      tabHistory={props.tabHistory}
    >
      <Steps {...props} onDone={() => setDone(true)} />
    </Sheet>
  );
}

const PASTE_CSS = `
.otb-paste textarea { width: 100%; box-sizing: border-box; padding: var(--ot-space-2); border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: var(--ot-bg); color: var(--ot-text); font: inherit; font-size: var(--ot-text-lg); resize: vertical; }
.otb-paste-small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otb-paste-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otb-paste-buttons .ot-btn { min-height: var(--ot-control); }
.otb-paste-found { font-weight: 700; }
.otb-paste-first { margin: 0; padding-left: 2em; }
.otb-paste h3 { font-size: var(--ot-text-base); }
.otb-unplaced { list-style: none; margin: 0; padding: 0; }
.otb-unplaced > li { display: flex; flex-direction: column; gap: var(--ot-space-2); padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.otb-paste-line { font-weight: 600; overflow-wrap: anywhere; }
.otb-paste fieldset { margin: 0; padding: 0; border: 0; }
.otb-paste fieldset label { display: flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); }
.otb-file-input { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
`;

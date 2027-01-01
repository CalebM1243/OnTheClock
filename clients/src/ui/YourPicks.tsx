/** "Your picks and ours" in the draft report (issue #2466). It says where the two parted
 * and what became of our player, and judges neither. */
import type { JSX } from "preact";

import {
  loadPickNotes,
  pickNoteStore,
  type DraftNotes,
  type PickNote,
} from "../dashboard/pick-notes";

const COUNT = ["None", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];

function differing(note: PickNote): string {
  const { round, took, ours, went } = note;
  const gone =
    went === undefined
      ? "Nobody took him."
      : `He went ${went} ${went === 1 ? "pick" : "picks"} later.`;
  return `Round ${round}: you took ${took?.name ?? ""}, we said ${ours.name}. ${gone}`;
}

export function yourPicksWords(notes: DraftNotes): {
  readonly first: string;
  readonly different: readonly string[];
  readonly after: readonly string[];
} | null {
  const made = notes.picks.filter((note) => note.took !== undefined);
  if (made.length === 0) return null;
  const parted = made.filter((note) => note.took?.id !== note.ours.id);
  const same = made.length - parted.length;
  const times = same === 1 ? "time" : "times";
  const after: string[] = [];
  const close = parted.filter((note) => note.tossUp).length;
  if (close > 0) {
    after.push(`${COUNT[close] ?? close} of these ${close === 1 ? "was" : "were"} a toss-up.`);
  }
  const left = notes.made - made.length;
  if (left > 0) {
    after.push(
      `${left} of your ${notes.made} picks ${left === 1 ? "isn't" : "aren't"} counted: no final ` +
        "answer was on this screen.",
    );
  }
  return {
    first: `You took our pick ${same} ${times} out of ${made.length}.`,
    different: parted.map(differing),
    after,
  };
}

/** `reportKey`: the report's, which starts with its draft's id. */
export function YourPicks({ reportKey }: { readonly reportKey: string }): JSX.Element | null {
  const store = pickNoteStore();
  const draftId = reportKey.slice(0, reportKey.lastIndexOf(":"));
  const notes = store === null ? null : loadPickNotes(store, draftId);
  const words = notes === null ? null : yourPicksWords(notes);
  if (words === null) return null;
  return (
    <details class="otc-why otc-report-how">
      <summary>Your picks and ours</summary>
      <p class="otc-report-line">{words.first}</p>
      {words.different.length > 0 && (
        <ul>
          {words.different.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {words.after.map((line) => (
        <p key={line} class="otc-report-line">
          {line}
        </p>
      ))}
    </details>
  );
}

/**
 * "Paste picks" on a draft entered by hand: one box for the picks so far, a check of what
 * they would do, and one press to add them all, or to take them back (issue #3266).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { enterPicks, handEntry, undoPick, type Client, type PracticeState } from "./load";
import {
  MAX_PASTE,
  SKIP,
  UNLISTED,
  numbered,
  planPicks,
  readPicks,
  type Open,
  type Read,
  type Row,
} from "./paste-picks";
import type { Sender } from "./Board";
import type { PracticeEntry } from "../core/api.gen";

const picks = (n: number): string => `${n} ${n === 1 ? "pick" : "picks"}`;

const place = (pick: Open): string => `${pick.round}.${String(pick.roundPick).padStart(2, "0")}`;

interface Checked {
  readonly read: Read;
  readonly entry: PracticeEntry;
}

/** One line of the check: where it goes and who, and the choice when it isn't clear. */
function CheckedRow(props: {
  readonly row: Row;
  readonly choose: (at: number, playerId: string) => void;
}): JSX.Element {
  const { row, choose } = props;
  const at = row.at;
  return (
    <li>
      {row.pick === null ? null : (
        <strong>
          {place(row.pick)} {row.pick.isYou ? "You" : row.pick.team}
        </strong>
      )}
      <span>{row.name || "Who is this?"}</span>
      {row.note === null ? null : <small>{row.note}</small>}
      {row.maybe === null || at === null ? null : (
        <>
          <q>{row.line}</q>
          {row.maybe.map((p) => (
            <button
              key={p.playerId}
              type="button"
              class="otp-secondary"
              aria-pressed={row.playerId === p.playerId}
              onClick={() => choose(at, p.playerId)}
            >
              {p.name} ({[p.position, p.nflTeam].filter(Boolean).join(", ")})
            </button>
          ))}
          <button
            type="button"
            class="otp-secondary"
            aria-pressed={row.playerId === UNLISTED}
            onClick={() => choose(at, UNLISTED)}
          >
            Not on the list
          </button>
          <button
            type="button"
            class="otp-secondary"
            aria-pressed={row.playerId === SKIP}
            onClick={() => choose(at, SKIP)}
          >
            Leave it out
          </button>
        </>
      )}
    </li>
  );
}

/** What the paste would do, and the button that does it. */
function Check(props: {
  readonly checked: Checked;
  readonly busy: boolean;
  readonly add: (playerIds: readonly string[], pickNo: number) => void;
}): JSX.Element {
  const { read, entry } = props.checked;
  const [choices, setChoices] = useState<ReadonlyMap<number, string>>(new Map());
  const [newestFirst, setNewestFirst] = useState(false);
  const plan = planPicks(read.lines, entry.players, entry.open, choices, newestFirst);
  const first = entry.open[0];
  const count = plan.playerIds.length;
  const choose = (at: number, id: string): void => setChoices(new Map(choices).set(at, id));
  return (
    <>
      <p class="otp-note" role="status">
        {read.lines.length === 0 ? "No players found in that." : `${picks(count)} to add.`}
        {read.dropped === 0
          ? ""
          : ` ${read.dropped} ${read.dropped === 1 ? "line" : "lines"} without a player left out.`}
        {plan.unsaid > 0
          ? ` Say who ${plan.unsaid === 1 ? "1 name is" : `${plan.unsaid} names are`}.`
          : ""}
      </p>
      {read.lines.length === 0 || numbered(read.lines) ? null : (
        <label>
          <input
            type="checkbox"
            checked={newestFirst}
            onChange={(e) => setNewestFirst(e.currentTarget.checked)}
          />
          Newest first
        </label>
      )}
      <ol>
        {plan.rows.map((row) => (
          <CheckedRow key={`${row.at ?? ""}-${row.pick?.pickNo ?? ""}`} row={row} choose={choose} />
        ))}
      </ol>
      {count === 0 || first === undefined ? null : (
        <button
          type="button"
          class="otp-secondary"
          disabled={props.busy || plan.unsaid > 0}
          onClick={() => props.add(plan.playerIds, first.pickNo)}
        >
          Add {picks(count)}
        </button>
      )}
    </>
  );
}

export function PastePicks(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly sender: Sender;
}): JSX.Element {
  const { api, draft, sender } = props;
  const [text, setText] = useState("");
  const [checked, setChecked] = useState<Checked | null>(null);
  const [added, setAdded] = useState<{ count: number; made: number } | null>(null);
  // A check is of the board as it stood: any pick makes it stale.
  useEffect(() => setChecked(null), [draft.draftId, draft.picksMade]);
  const check = (): void => {
    void handEntry(api, draft.draftId).then((answer) => {
      if (!answer.ok) {
        sender.setProblem(answer.message);
        return;
      }
      const read = readPicks(text, answer.value.players, draft.teams);
      sender.setProblem(null);
      setChecked({ read, entry: answer.value });
    });
  };
  const add = (playerIds: readonly string[], pickNo: number): void =>
    sender.send(async () => {
      const answer = await enterPicks(api, draft.draftId, playerIds, pickNo);
      if (answer.ok) {
        setAdded({ count: playerIds.length, made: answer.value.picksMade });
        setText("");
      }
      return answer;
    });
  const takeBack = (count: number): void =>
    sender.send(async () => {
      const answer = await undoPick(api, draft.draftId, draft.picksMade, count);
      if (answer.ok) setAdded(null);
      return answer;
    });
  return (
    <>
      {added === null || added.made !== draft.picksMade ? null : (
        <div class="otp-undo">
          <button
            type="button"
            class="otp-secondary"
            disabled={!draft.canUndo || sender.busy}
            onClick={() => takeBack(added.count)}
          >
            Take back the {picks(added.count)} you pasted
          </button>
        </div>
      )}
      <details class="otp-paste">
        <summary>Paste picks</summary>
        <div>
          <textarea
            aria-label="The picks so far, one a line"
            placeholder="One pick a line, copied from your draft page or a sheet"
            maxLength={MAX_PASTE}
            value={text}
            onInput={(e) => {
              setText(e.currentTarget.value);
              setChecked(null);
            }}
          />
          <button type="button" class="otp-secondary" disabled={text.trim() === ""} onClick={check}>
            Check them
          </button>
          {checked === null ? null : <Check checked={checked} busy={sender.busy} add={add} />}
        </div>
      </details>
    </>
  );
}

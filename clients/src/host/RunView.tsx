/** The draft as it goes: who is up, the search, the board, and what is taken away after. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { Board } from "./Board";
import { download, drawBoard, teamList, toCsv } from "./exports";
import {
  clockWords,
  type Draft,
  enter,
  onClock,
  ownerOf,
  pause,
  pickLabel,
  type Player,
  queue,
  remove,
  skip,
  teamName,
  trade,
  undo,
} from "./model";
import { OpenFile } from "./OpenFile";
import type { Listed } from "./players";
import { Search } from "./Search";
import { useTime } from "./use-draft";

export interface RunProps {
  readonly draft: Draft;
  readonly players: readonly Listed[];
  readonly now: () => number;
  readonly set: (draft: Draft | null) => void;
}

/** Who is up and who is next, with the clock. */
export function Up(props: { readonly draft: Draft; readonly now: () => number }): JSX.Element {
  const { draft } = props;
  const time = useTime(props.now, draft.clock.endsAt !== null);
  const [up, next] = queue(draft);
  const name = (n: number): string => teamName(draft.setup, ownerOf(draft, n));
  const clock = clockWords(draft.clock, time);
  if (up === undefined) {
    return <p class="oth-up">The draft is done.</p>;
  }
  return (
    <div class="oth-up">
      <p role="status">
        <span class="oth-label">Pick {pickLabel(draft.setup, up)}</span>
        <strong>{name(up)}</strong>
        {next === undefined ? null : <span class="oth-label">Next: {name(next)}</span>}
      </p>
      {clock !== null && (
        <span class="oth-time" role="timer" aria-label="Time left">
          {draft.clock.left === null ? clock : `${clock} paused`}
        </span>
      )}
    </div>
  );
}

/** The pick a tap on the board opened: another player, another team, kept, or empty. */
function Change(props: RunProps & { readonly pickNo: number; readonly close: () => void }) {
  const { draft, pickNo, set, now, close } = props;
  const entry = draft.picks[pickNo];
  const [kept, setKept] = useState(entry?.kept ?? draft.log.length === 0);
  return (
    <section class="ots-card oth-change" aria-label="Change a pick">
      <h2>
        Pick {pickLabel(draft.setup, pickNo)}
        {entry === undefined ? "" : `: ${entry.player.name}`}
      </h2>
      <Search
        draft={draft}
        players={props.players}
        pickNo={pickNo}
        onPlayer={(player) => {
          set(enter(draft, pickNo, player, kept, now()));
          close();
        }}
      />
      <label class="oth-check">
        <input type="checkbox" checked={kept} onChange={(e) => setKept(e.currentTarget.checked)} />
        Kept from last season
      </label>
      <label class="oth-number">
        <span>Whose pick</span>
        <select
          value={String(ownerOf(draft, pickNo))}
          onChange={(e) => set(trade(draft, pickNo, Number(e.currentTarget.value), now()))}
        >
          {draft.setup.teams.map((name, team) => (
            <option key={team} value={String(team)}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <div class="oth-row">
        {entry !== undefined && (
          <button
            type="button"
            class="ot-btn"
            onClick={() => {
              set(remove(draft, pickNo, now()));
              close();
            }}
          >
            Empty this pick
          </button>
        )}
        <button type="button" class="ot-btn" onClick={close}>
          Close
        </button>
      </div>
    </section>
  );
}

function Controls(props: RunProps): JSX.Element {
  const { draft, set, now } = props;
  const running = draft.clock.endsAt !== null || draft.clock.left !== null;
  return (
    <div class="oth-row">
      <button
        type="button"
        class="ot-btn"
        disabled={draft.log.length === 0}
        onClick={() => set(undo(draft, now()))}
      >
        Undo
      </button>
      <button
        type="button"
        class="ot-btn"
        disabled={onClock(draft) === null}
        onClick={() => set(skip(draft, now()))}
      >
        Skip for now
      </button>
      {running && (
        <button type="button" class="ot-btn" onClick={() => set(pause(draft, now()))}>
          {draft.clock.left === null ? "Pause" : "Go on"}
        </button>
      )}
      <button
        type="button"
        class="ot-btn"
        onClick={() => window.open("?tv", "handcuff-tv", "width=1280,height=720")}
      >
        Open the TV window
      </button>
    </div>
  );
}

function picture(draft: Draft): void {
  const canvas = document.createElement("canvas");
  if (!drawBoard(draft.setup, draft, canvas)) return;
  canvas.toBlob((blob) => {
    if (blob !== null) download("draft-board.png", blob);
  });
}

/** After the draft, or any time: the files, the print and a fresh start. */
function Take(props: RunProps): JSX.Element {
  const { draft, set } = props;
  const [sure, setSure] = useState(false);
  const file = (name: string, text: string, type: string): void =>
    download(name, new Blob([text], { type }));
  return (
    <div class="oth-row">
      <button
        type="button"
        class="ot-btn"
        onClick={() => file("draft.json", JSON.stringify(draft), "application/json")}
      >
        Save a file
      </button>
      <OpenFile onDraft={set} />
      <button
        type="button"
        class="ot-btn"
        onClick={() => file("draft.csv", toCsv(draft), "text/csv")}
      >
        Spreadsheet
      </button>
      <button type="button" class="ot-btn" onClick={() => picture(draft)}>
        Picture of the board
      </button>
      <button type="button" class="ot-btn" onClick={() => window.print()}>
        Print team lists
      </button>
      <button type="button" class="ot-btn" onClick={() => (sure ? set(null) : setSure(true))}>
        {sure ? "Yes, clear this draft" : "Start over"}
      </button>
    </div>
  );
}

/** Each team's players, on paper only. */
function Lists({ draft }: { readonly draft: Draft }): JSX.Element {
  return (
    <div class="oth-lists">
      {draft.setup.teams.map((name, team) => (
        <section key={team}>
          <h2>{name}</h2>
          <ul>
            {teamList(draft, team).map((seat, at) => (
              <li key={at}>
                <b>{seat.spot}</b>{" "}
                {seat.entry === null
                  ? ""
                  : [seat.entry.player.name, seat.entry.player.team].filter(Boolean).join(", ")}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function RunView(props: RunProps): JSX.Element {
  const { draft, set, now, players } = props;
  const [changing, setChanging] = useState<number | null>(null);
  const up = onClock(draft);
  const take = (player: Player): void => {
    if (up !== null) set(enter(draft, up, player, false, now()));
  };
  return (
    <>
      <div class="oth-run">
        <Up draft={draft} now={now} />
        {changing === null ? (
          up !== null && <Search draft={draft} players={players} pickNo={null} onPlayer={take} />
        ) : (
          <Change key={changing} {...props} pickNo={changing} close={() => setChanging(null)} />
        )}
        <Controls {...props} />
        <Board draft={draft} onPick={setChanging} />
        <Take {...props} />
      </div>
      <Lists draft={draft} />
    </>
  );
}

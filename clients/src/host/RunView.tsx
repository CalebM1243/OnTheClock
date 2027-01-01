/** The draft as it goes: who is up, the search, the board, and what is taken away after. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { Board } from "./Board";
import { download, drawBoard, teamList, toCsv } from "./exports";
import { PrintNote } from "../site/PrintNote";
import {
  clockWords,
  type Draft,
  endBreak,
  enter,
  onClock,
  ownerOf,
  pause,
  pickLabel,
  type Player,
  queue,
  remove,
  skip,
  startBreak,
  takenAt,
  teamName,
  type Timed,
  trade,
  undo,
} from "./model";
import type { Held } from "./keep";
import { OpenFile } from "./OpenFile";
import type { Listed } from "./players";
import { Search } from "./Search";
import { Teams } from "./Teams";
import { useTime } from "./use-draft";

export interface RunProps {
  readonly draft: Draft;
  readonly players: readonly Listed[];
  readonly now: () => number;
  readonly set: (draft: Held | null) => void;
}

/** Who has a player, apart from the pick being changed. */
const takenBy =
  (draft: Draft, except?: number) =>
  (playerId: string): string | null => {
    const at = takenAt(draft, playerId, except);
    return at === null ? null : teamName(draft.setup, ownerOf(draft, at));
  };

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
        takenBy={takenBy(draft, pickNo)}
        players={props.players}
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

const BREAKS = [5, 10, 15];

interface BreakProps {
  readonly draft: Timed;
  readonly now: () => number;
  readonly set: (draft: Timed) => void;
  /** Nothing left to come back to. */
  readonly over: boolean;
}

/** Break for some minutes, or back to the draft. */
export function Break(props: BreakProps): JSX.Element {
  const { draft, set, now } = props;
  const [choosing, setChoosing] = useState(false);
  if (draft.recess) {
    return (
      <button type="button" class="ot-btn" onClick={() => set(endBreak(draft, now()))}>
        Resume
      </button>
    );
  }
  return (
    <>
      <button
        type="button"
        class="ot-btn"
        aria-expanded={choosing}
        disabled={props.over}
        onClick={() => setChoosing(!choosing)}
      >
        Break
      </button>
      {choosing &&
        BREAKS.map((minutes) => (
          <button
            key={minutes}
            type="button"
            class="ot-btn"
            onClick={() => {
              setChoosing(false);
              set(startBreak(draft, minutes, now()));
            }}
          >
            {minutes} minutes
          </button>
        ))}
    </>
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
      {running && !draft.recess && (
        <button type="button" class="ot-btn" onClick={() => set(pause(draft, now()))}>
          {draft.clock.left === null ? "Pause" : "Go on"}
        </button>
      )}
      <Break
        draft={draft}
        now={now}
        set={(next) => set(next as Draft)}
        over={onClock(draft) === null}
      />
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

/** After the draft, or any time: the files, the print and a fresh start. Once it is over,
 * what is taken away comes first. */
function Take(props: RunProps): JSX.Element {
  const { draft, set } = props;
  const [sure, setSure] = useState(false);
  const file = (name: string, text: string, type: string): void =>
    download(name, new Blob([text], { type }));
  const button = (label: string, press: () => void): JSX.Element => (
    <button key={label} type="button" class="ot-btn" onClick={press}>
      {label}
    </button>
  );
  const save = [
    button("Save a file", () => file("draft.json", JSON.stringify(draft), "application/json")),
    <OpenFile key="open" onDraft={set} />,
  ];
  const away = [
    button("Picture of the board", () => picture(draft)),
    button("Spreadsheet", () => file("draft.csv", toCsv(draft), "text/csv")),
    button("Print team lists", () => window.print()),
  ];
  return (
    <div class="oth-row">
      {onClock(draft) === null ? [...away, ...save] : [...save, ...away]}
      {button(sure ? "Yes, clear this draft" : "Start over", () =>
        sure ? set(null) : setSure(true),
      )}
      <PrintNote class="oth-printnote" />
    </div>
  );
}

/** The board or the teams: the teams once every pick is in, until the other is chosen. */
function useView(done: boolean) {
  const [chosen, setChosen] = useState<{ readonly done: boolean; readonly teams: boolean }>();
  const teams = chosen !== undefined && chosen.done === done ? chosen.teams : done;
  return { teams, show: (next: boolean) => setChosen({ done, teams: next }) };
}

function Switch(props: { readonly teams: boolean; readonly show: (teams: boolean) => void }) {
  return (
    <div class="ot-seg oth-switch" role="group" aria-label="What to show">
      {([false, true] as const).map((teams) => (
        <button
          key={String(teams)}
          type="button"
          aria-pressed={props.teams === teams}
          onClick={() => props.show(teams)}
        >
          {teams ? "Teams" : "Board"}
        </button>
      ))}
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
  const view = useView(up === null);
  const take = (player: Player): void => {
    if (up !== null) set(enter(draft, up, player, false, now()));
  };
  return (
    <>
      <div class="oth-run">
        <Up draft={draft} now={now} />
        {changing === null ? (
          up !== null && <Search takenBy={takenBy(draft)} players={players} onPlayer={take} />
        ) : (
          <Change key={changing} {...props} pickNo={changing} close={() => setChanging(null)} />
        )}
        <Controls {...props} />
        {up === null && <Take {...props} />}
        <Switch teams={view.teams} show={view.show} />
        {view.teams ? <Teams draft={draft} /> : <Board draft={draft} onPick={setChanging} />}
        {up !== null && <Take {...props} />}
      </div>
      <Lists draft={draft} />
    </>
  );
}

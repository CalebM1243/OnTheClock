/** The form a note on a leaguemate is written in (#3047). Fetched when it is first opened. */
import type { JSX } from "preact";
import { useEffect, useId, useRef, useState } from "preact/hooks";

import type { MateMark } from "../core/api.gen";
import { browserStore } from "../site/browser-store";
import { nameFinder, type FoundName } from "../site/find-names";
import { loadNames } from "../site/load-names";
import { CLUBS } from "../teams/clubs";
import type { EditorProps } from "./MateNote";
import { canAdd, MARKS, markWords, MAX_MATE_NOTE, toggled } from "./words";

export const EDITOR_CSS = `
.omn-form { display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; }
.omn-form > label { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.omn-picks { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.omn-picks button { min-height: var(--ot-control); padding: 0 14px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); background: none; color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); cursor: pointer; }
.omn-picks button[aria-pressed="true"] { border-color: var(--ot-accent-text); background: var(--ot-raised); font-weight: 700; }
.omn-picks button:disabled { color: var(--ot-muted); cursor: default; }
@media (forced-colors: active) { .omn-picks button[aria-pressed="true"] { border: 2px solid Highlight; } }
.omn-whom { display: grid; gap: var(--ot-space-2); }
.omn-whom ul { margin: 0; padding: 0; list-style: none; }
.omn-whom li button { width: 100%; min-height: var(--ot-control); padding: 0 12px; border: 0; border-top: 1px solid var(--ot-line); background: none; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
`;

export function Editor(props: EditorProps): JSX.Element {
  const [text, setText] = useState(props.note?.note ?? "");
  const [marks, setMarks] = useState<readonly MateMark[]>(props.note?.marks ?? []);
  /** "Always reaches for…" is pressed and nobody is chosen yet. */
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  useEffect(() => box.current?.focus({ preventScroll: true }), []);
  const save = async (note: string, kept: readonly MateMark[]): Promise<void> => {
    setBusy(true);
    const said = await props.mates.save(props.managerId, { name: props.name, note, marks: kept });
    setBusy(false);
    setWrong(said);
    if (said === "") props.onDone();
  };
  const press = (kind: MateMark["kind"]): void => {
    const on = marks.some((m) => m.kind === kind);
    if (kind === "reaches" && !on) setAsking(!asking);
    else setMarks(toggled(marks, { kind, club: null, player: null, playerId: null }));
  };
  return (
    <form
      class="omn-form"
      onSubmit={(event) => {
        event.preventDefault();
        void save(text.trim(), marks);
      }}
    >
      <label for={`${id}-text`}>Only you see this</label>
      <textarea
        id={`${id}-text`}
        ref={box}
        rows={3}
        maxLength={MAX_MATE_NOTE}
        placeholder="Wants Smith in round 3"
        value={text}
        onInput={(event) => setText(event.currentTarget.value)}
      />
      <div class="omn-picks" role="group" aria-label="Quick marks, up to three">
        {MARKS.map(({ kind, words }) => {
          const on = marks.find((m) => m.kind === kind);
          return (
            <button
              key={kind}
              type="button"
              aria-pressed={on !== undefined || (kind === "reaches" && asking)}
              disabled={!canAdd(marks, kind)}
              onClick={() => press(kind)}
            >
              {on === undefined ? words : markWords(on)}
            </button>
          );
        })}
      </div>
      {asking && (
        <ForWhom
          onChoose={(who) => {
            setAsking(false);
            setMarks(toggled(marks, { kind: "reaches", ...who }));
          }}
        />
      )}
      {wrong !== "" && <p role="alert">{wrong}</p>}
      <Buttons
        busy={busy}
        onDone={props.onDone}
        onRemove={props.note === undefined ? null : () => void save("", [])}
      />
    </form>
  );
}

function Buttons(props: {
  readonly busy: boolean;
  readonly onDone: () => void;
  readonly onRemove: (() => void) | null;
}): JSX.Element {
  return (
    <div class="omn-buttons">
      <button type="submit" class="ot-btn" data-kind="primary" disabled={props.busy}>
        Save
      </button>
      <button type="button" class="ot-btn" onClick={props.onDone}>
        Cancel
      </button>
      {props.onRemove !== null && (
        <button type="button" class="ot-btn" disabled={props.busy} onClick={props.onRemove}>
          Remove
        </button>
      )}
    </div>
  );
}

type Who = Pick<MateMark, "club" | "player" | "playerId">;

/** The club or player someone always reaches for. */
function ForWhom(props: { readonly onChoose: (who: Who) => void }): JSX.Element {
  const [typed, setTyped] = useState("");
  const [find, setFind] = useState<((typed: string) => readonly FoundName[]) | null>(null);
  useEffect(() => {
    let live = true;
    void loadNames(browserStore()).then((rows) => {
      if (live && rows !== null) setFind(() => nameFinder(rows));
    });
    return () => void (live = false);
  }, []);
  return (
    <div class="omn-whom">
      <select
        aria-label="A club they reach for"
        onChange={(event) => {
          const club = event.currentTarget.value;
          if (club !== "") props.onChoose({ club, player: null, playerId: null });
        }}
      >
        <option value="">Choose a club</option>
        {CLUBS.map((club) => (
          <option key={club.code} value={club.code}>
            {club.city} {club.name}
          </option>
        ))}
      </select>
      {find !== null && (
        <>
          <input
            type="search"
            aria-label="Or a player they reach for"
            placeholder="Or type a player's name"
            value={typed}
            onInput={(event) => setTyped(event.currentTarget.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.preventDefault();
            }}
          />
          <ul>
            {find(typed).map((one) => (
              <li key={one.playerId}>
                <button
                  type="button"
                  onClick={() =>
                    props.onChoose({ club: null, player: one.name, playerId: one.playerId })
                  }
                >
                  {one.name}{" "}
                  <small>{[one.position, one.team].filter((w) => w !== null).join(" · ")}</small>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

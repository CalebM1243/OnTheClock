/** The person's own note on one leaguemate: what it says, and the form to write it (#3047). */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { MateNote as Note } from "../core/api.gen";
import { part } from "../site/later";
import type { Mates } from "./use-mates";
import { markWords } from "./words";

/** The form is a script of its own, fetched when a note is first written. */
const form = part(
  "mate-editor",
  () => import("./Editor"),
  (it) => it.EDITOR_CSS,
);

export interface MateNoteProps {
  readonly managerId: string;
  /** The team's name, kept with the note to know it by next season. */
  readonly name: string;
  readonly mates: Mates;
  readonly title: "h3" | "h4";
}

export function MateNote(props: MateNoteProps): JSX.Element | null {
  const { mates, name, title: Title } = props;
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const back = useRef(false);
  useEffect(() => {
    if (!open && back.current) button.current?.focus();
    back.current = open;
  }, [open]);
  if (mates.notes === null) return null;
  const note = mates.notes.get(props.managerId);
  return (
    <section class="omn" aria-label={`Your note on ${name}`}>
      <Title>Your note</Title>
      {open ? (
        <Later {...props} note={note} onDone={() => setOpen(false)} />
      ) : (
        <>
          {note !== undefined && <Said note={note} />}
          <button type="button" class="ot-btn" ref={button} onClick={() => setOpen(true)}>
            {note === undefined ? "Add a note" : "Change your note"}
            <span class="ot-sr"> on {name}</span>
          </button>
        </>
      )}
    </section>
  );
}

export function Said({ note }: { readonly note: Pick<Note, "note" | "marks"> }): JSX.Element {
  return (
    <>
      {note.marks.length > 0 && (
        <ul class="omn-marks">
          {note.marks.map((mark) => (
            <li key={mark.kind}>{markWords(mark)}</li>
          ))}
        </ul>
      )}
      {note.note !== "" && <p class="omn-words">{note.note}</p>}
    </>
  );
}

export interface EditorProps extends MateNoteProps {
  readonly note: Note | undefined;
  readonly onDone: () => void;
}

function Later(props: EditorProps): JSX.Element {
  const it = form.useIt("the form");
  return it.here === null ? it.wait : <it.here.Editor {...props} />;
}

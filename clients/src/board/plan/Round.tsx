/** One round of My plan as a card: its choices with faces, who is likely there to press, a
 * search and a note. Everything offered is offered only: nothing is added without a press. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardPlayer, PlanPlayer, PlanRound } from "../../core/api.gen";
import { Choices, Open, useFocusIn } from "./Choices";
import {
  alsoIn,
  CHOICES,
  NOTE_LIMIT,
  planned,
  roundOf,
  rowTitle,
  type Likely,
  type PlanRow,
} from "./model";

export interface RoundProps {
  readonly row: PlanRow;
  readonly rounds: readonly PlanRound[];
  /** Every player on the board, for faces' byes and the search. */
  readonly players: readonly BoardPlayer[];
  readonly likely: readonly Likely[];
  readonly onChange: (round: PlanRound) => void;
}

const pickWords = (row: PlanRow): string | null => {
  if (row.picks === null) return null;
  if (row.picks.length === 0) return "no pick";
  return `pick${row.picks.length === 1 ? "" : "s"} ${row.picks.join(" and ")}`;
};

export function Round(props: RoundProps): JSX.Element {
  const { row, rounds, onChange } = props;
  const mine = roundOf(rounds, row.round);
  const players = mine.players ?? [];
  const card = useRef<HTMLLIElement>(null);
  const focus = useFocusIn(card);
  const set = (next: readonly PlanPlayer[]): void => onChange({ ...mine, players: [...next] });
  const add = (player: BoardPlayer): void => {
    set([...players, planned(player)]);
    focus(".otbp-chip, .otbp-more");
  };
  const title = rowTitle(row);
  const pick = pickWords(row);
  // An empty round is one line until it is asked for; one that held something stays open.
  const [open, setOpen] = useState(players.length > 0 || Boolean(mine.note));
  const unfold = (): void => {
    setOpen(true);
    focus(".otbp-chip, .otbp-more, input");
  };
  if (!open && players.length === 0 && !mine.note)
    return (
      <li class="otbp-round" data-folded="true" ref={card} tabIndex={-1} aria-label={title}>
        <button type="button" class="otbp-unfold" aria-label={`Fill ${title}`} onClick={unfold}>
          <b>Round {row.round}</b>
          {pick !== null && <span class="otbp-pick">{pick}</span>}
          <span class="otbp-add" aria-hidden="true">
            Add
          </span>
        </button>
      </li>
    );
  return (
    <li class="otbp-round" ref={card} tabIndex={-1} aria-label={title}>
      <h3>
        Round {row.round}
        {pick !== null && <span class="otbp-pick">{pick}</span>}
      </h3>
      {players.length > 0 && (
        <Choices
          players={players}
          onSet={set}
          focus={focus}
          notesOf={(player) => roundNotes(props, player.playerId)}
        />
      )}
      {players.length < CHOICES && (
        <Open
          {...props}
          chips={`Likely there in ${title}`}
          held={players}
          title={title}
          onAdd={add}
        />
      )}
      <Note title={title} note={mine.note ?? ""} onNote={(note) => onChange({ ...mine, note })} />
    </li>
  );
}

/** His week off, and the other rounds that hold him. */
function roundNotes(props: RoundProps, id: string): readonly (JSX.Element | false)[] {
  const bye = props.players.find((p) => p.playerId === id)?.bye ?? null;
  const twice = alsoIn(props.rounds, props.row.round, id);
  return [
    bye !== null && <span>bye {bye}</span>,
    twice.length > 0 && <span>also round {twice.join(", ")}</span>,
  ];
}

/** The note stays folded away until there is one. */
function Note(props: {
  readonly title: string;
  readonly note: string;
  readonly onNote: (note: string) => void;
}): JSX.Element {
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  if (!open && props.note === "")
    return (
      <button
        type="button"
        class="otbp-more"
        aria-label={`Add a note to ${props.title}`}
        onClick={() => setOpen(true)}
      >
        Add a note
      </button>
    );
  return (
    <input
      ref={input}
      class="otbp-note"
      type="text"
      maxLength={NOTE_LIMIT}
      aria-label={`Note for ${props.title}`}
      placeholder="Note"
      value={props.note}
      onChange={(e) => props.onNote(e.currentTarget.value.trim())}
    />
  );
}

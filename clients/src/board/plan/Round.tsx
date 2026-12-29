/** One round of My plan as a card: its choices with faces, who is likely there to press, a
 * search and a note. Everything offered is offered only: nothing is added without a press. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardPlayer, PlanPlayer, PlanRound } from "../../core/api.gen";
import { TapName } from "../../player/Tap";
import { Icon } from "../../site/Icon";
import { PlayerMeta } from "../../ui/PlayerMeta";
import { PlayerPic } from "../../ui/PlayerPic";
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
import { Search } from "./Search";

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

/** Keeps the keyboard in the card when the control it was on is gone: to `find` in it. */
function useFocusIn(card: { readonly current: HTMLLIElement | null }) {
  const [find, setFind] = useState<{ selector: string }>();
  useEffect(() => {
    if (find === undefined) return;
    const found = card.current?.querySelector<HTMLElement>(find.selector);
    (found ?? card.current)?.focus({ preventScroll: true });
  }, [find]);
  return (selector: string): void => setFind({ selector });
}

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
  return (
    <li class="otbp-round" ref={card} tabIndex={-1} aria-label={title}>
      <h3>
        Round {row.round}
        {pick !== null && <span class="otbp-pick">{pick}</span>}
      </h3>
      {players.length > 0 && (
        <Choices {...props} all={props.players} players={players} onSet={set} focus={focus} />
      )}
      {players.length < CHOICES && <Open {...props} held={players} title={title} onAdd={add} />}
      <Note title={title} note={mine.note ?? ""} onNote={(note) => onChange({ ...mine, note })} />
    </li>
  );
}

function Choices(
  props: Pick<RoundProps, "row" | "rounds"> & {
    readonly players: readonly PlanPlayer[];
    readonly onSet: (players: readonly PlanPlayer[]) => void;
    readonly focus: (selector: string) => void;
    readonly all: readonly BoardPlayer[];
  },
): JSX.Element {
  return (
    <ol class="otbp-choices">
      {props.players.map((player, i) => (
        <Choice key={player.playerId} {...props} player={player} at={i} />
      ))}
    </ol>
  );
}

function Choice(
  props: Pick<RoundProps, "row" | "rounds"> & {
    readonly players: readonly PlanPlayer[];
    readonly onSet: (players: readonly PlanPlayer[]) => void;
    readonly focus: (selector: string) => void;
    readonly all: readonly BoardPlayer[];
    readonly player: PlanPlayer;
    readonly at: number;
  },
): JSX.Element {
  const { players, player, at, onSet, focus } = props;
  const twice = alsoIn(props.rounds, props.row.round, player.playerId);
  const bye = props.all.find((p) => p.playerId === player.playerId)?.bye ?? null;
  const up = (): void => {
    const next = [...players];
    next.splice(at - 1, 2, player, ...players.slice(at - 1, at));
    onSet(next);
    focus(at > 1 ? `[data-up="${player.playerId}"]` : `[data-remove="${player.playerId}"]`);
  };
  const remove = (): void => {
    onSet(players.filter((other) => other !== player));
    focus("[data-remove], .otbp-chip, .otbp-more");
  };
  return (
    <li class="otbp-choice" data-first={at === 0 ? "" : undefined}>
      <span class="otbp-n">{at + 1}</span>
      <PlayerPic player={player} source="sleeper" size="m" />
      <span class="otbp-who">
        <strong>
          <TapName player={player}>{player.name}</TapName>
        </strong>
        <PlayerMeta
          player={player}
          notes={[
            bye !== null && <span>bye {bye}</span>,
            twice.length > 0 && <span>also round {twice.join(", ")}</span>,
          ]}
        />
      </span>
      {at > 0 && (
        <button
          type="button"
          class="otbp-icon otbp-up"
          data-up={player.playerId}
          aria-label={`Move ${player.name} up`}
          onClick={up}
        >
          <Icon name="chevron-left" size={18} />
        </button>
      )}
      <button
        type="button"
        class="otbp-icon"
        data-remove={player.playerId}
        aria-label={`Remove ${player.name}`}
        onClick={remove}
      >
        <Icon name="x" size={18} />
      </button>
    </li>
  );
}

/** A round with room: who is likely there, and the search behind "More". */
function Open(
  props: Pick<RoundProps, "likely" | "players"> & {
    readonly held: readonly PlanPlayer[];
    readonly title: string;
    readonly onAdd: (player: BoardPlayer) => void;
  },
): JSX.Element {
  const [searching, setSearching] = useState(false);
  return (
    <div class="otbp-add">
      {props.likely.length > 0 && (
        <ul class="otbp-chips" aria-label={`Likely there in ${props.title}`}>
          {props.likely.map(({ player, listed }) => (
            <li key={player.playerId}>
              <button
                type="button"
                class="otbp-chip"
                aria-label={`Add ${[player.name, player.position, player.team].filter(Boolean).join(", ")} to ${props.title}${listed ? ", on My list" : ""}`}
                onClick={() => props.onAdd(player)}
              >
                <PlayerPic player={player} source="sleeper" size="s" />
                <span>{player.name}</span>
                {listed && <Icon name="star" size={14} />}
              </button>
            </li>
          ))}
        </ul>
      )}
      {searching ? (
        <Search {...props} />
      ) : (
        <button
          type="button"
          class="otbp-more"
          aria-label={`Search players for ${props.title}`}
          onClick={() => setSearching(true)}
        >
          {props.likely.length > 0 ? "More" : "Add a player"}
        </button>
      )}
    </div>
  );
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

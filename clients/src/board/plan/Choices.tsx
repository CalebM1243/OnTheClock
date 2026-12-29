/** What a round of a snake's plan and a spot of an auction's share: the choices with faces, in
 * the person's order, and the chips and search that add one. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardPlayer, PlanPlayer } from "../../core/api.gen";
import { TapName } from "../../player/Tap";
import { Icon } from "../../site/Icon";
import { PlayerMeta } from "../../ui/PlayerMeta";
import { PlayerPic } from "../../ui/PlayerPic";
import { Search } from "./Search";

/** Keeps the keyboard in the card when the control it was on is gone: to `find` in it. */
export function useFocusIn(card: { readonly current: HTMLLIElement | null }) {
  const [find, setFind] = useState<{ selector: string }>();
  useEffect(() => {
    if (find === undefined) return;
    const found = card.current?.querySelector<HTMLElement>(find.selector);
    (found ?? card.current)?.focus({ preventScroll: true });
  }, [find]);
  return (selector: string): void => setFind({ selector });
}

interface ChoicesProps {
  readonly players: readonly PlanPlayer[];
  readonly onSet: (players: readonly PlanPlayer[]) => void;
  readonly focus: (selector: string) => void;
  readonly notesOf: (player: PlanPlayer) => readonly (JSX.Element | false)[];
}

export function Choices(props: ChoicesProps): JSX.Element {
  return (
    <ol class="otbp-choices">
      {props.players.map((player, i) => (
        <Choice key={player.playerId} {...props} player={player} at={i} />
      ))}
    </ol>
  );
}

function Choice(
  props: ChoicesProps & { readonly player: PlanPlayer; readonly at: number },
): JSX.Element {
  const { players, player, at, onSet, focus } = props;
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
        <PlayerMeta player={player} notes={props.notesOf(player)} />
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

export interface Offered {
  readonly player: BoardPlayer;
  /** From the person's own list. */
  readonly listed: boolean;
  /** His likely price, in an auction. */
  readonly price?: string;
}

/** A round or a spot with room: whom to offer, and the search behind "More". */
export function Open(props: {
  readonly likely: readonly Offered[];
  /** What the chips are, for a screen reader. */
  readonly chips: string;
  /** Every player the search may find. */
  readonly players: readonly BoardPlayer[];
  readonly held: readonly PlanPlayer[];
  readonly title: string;
  readonly onAdd: (player: BoardPlayer) => void;
}): JSX.Element {
  const [searching, setSearching] = useState(false);
  return (
    <div class="otbp-add">
      {props.likely.length > 0 && (
        <ul class="otbp-chips" aria-label={props.chips}>
          {props.likely.map(({ player, listed, price }) => (
            <li key={player.playerId}>
              <button
                type="button"
                class="otbp-chip"
                aria-label={`Add ${[price === undefined ? player.name : `${player.name} ${price}`, player.position, player.team].filter(Boolean).join(", ")} to ${props.title}${listed ? ", on My list" : ""}`}
                onClick={() => props.onAdd(player)}
              >
                <PlayerPic player={player} source="sleeper" size="s" />
                <span>{player.name}</span>
                {price !== undefined && <b>{price}</b>}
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
          aria-label={
            props.likely.length > 0
              ? `More players for ${props.title}`
              : `Add a player to ${props.title}`
          }
          onClick={() => setSearching(true)}
        >
          {props.likely.length > 0 ? "More" : "Add a player"}
        </button>
      )}
    </div>
  );
}

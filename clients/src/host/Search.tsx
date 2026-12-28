/** Three letters, Enter, done. A player already taken says who has him, and one the list
 * doesn't have is added by name. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { PlayerPic } from "../ui/PlayerPic";

import { type Draft, ownerOf, type Player, takenAt, teamName } from "./model";
import { byHand, type Listed, search } from "./players";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF", "LB", "DL", "DB"];

interface Option {
  readonly player: Listed;
  readonly taken: string | null;
}

function options(
  draft: Draft,
  players: readonly Listed[],
  typed: string,
  except: number | null,
): Option[] {
  return search(players, typed).map((player) => {
    const at = takenAt(draft, player.id, except ?? undefined);
    return { player, taken: at === null ? null : teamName(draft.setup, ownerOf(draft, at)) };
  });
}

/** The first one still to be had: what Enter takes before any arrow key. */
const firstFree = (found: readonly Option[]): number =>
  Math.max(
    0,
    found.findIndex((option) => option.taken === null),
  );

export function Search(props: {
  readonly draft: Draft;
  readonly players: readonly Listed[];
  /** The pick being changed, whose own player isn't "taken". */
  readonly pickNo: number | null;
  readonly onPlayer: (player: Player) => void;
}): JSX.Element {
  const [typed, setTyped] = useState("");
  const [moved, setMoved] = useState<number | null>(null);
  const found = options(props.draft, props.players, typed, props.pickNo);
  const at = moved ?? firstFree(found);
  const take = (option: Option | undefined): void => {
    if (option === undefined || option.taken !== null) return;
    props.onPlayer(option.player);
    setTyped("");
    setMoved(null);
  };
  const key = (event: KeyboardEvent): void => {
    if (event.key === "ArrowDown") setMoved(Math.min(found.length - 1, at + 1));
    else if (event.key === "ArrowUp") setMoved(Math.max(0, at - 1));
    else if (event.key === "Enter") take(found[at]);
    else if (event.key === "Escape") setTyped("");
    else return;
    event.preventDefault();
  };
  return (
    <div class="oth-search">
      <label>
        <span>Player</span>
        <input
          type="search"
          value={typed}
          autoComplete="off"
          enterKeyHint="done"
          onKeyDown={key}
          onInput={(event) => {
            setTyped(event.currentTarget.value);
            setMoved(null);
          }}
        />
      </label>
      {found.length > 0 && (
        <ul class="oth-found">
          {found.map((option, place) => (
            <li key={option.player.id}>
              <button
                type="button"
                data-at={place === at ? "" : undefined}
                disabled={option.taken !== null}
                onClick={() => take(option)}
              >
                <PlayerPic
                  player={{ ...option.player, playerId: option.player.id }}
                  source="sleeper"
                  size="s"
                />
                <b>{option.player.name}</b>{" "}
                <span>
                  {[option.player.position, option.player.team].filter(Boolean).join(" ")}
                  {option.taken === null ? "" : ` · taken by ${option.taken}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {typed.trim().length >= 3 && (
        <ByHand
          name={typed}
          onPlayer={(player) => {
            props.onPlayer(player);
            setTyped("");
          }}
        />
      )}
    </div>
  );
}

function ByHand(props: {
  readonly name: string;
  readonly onPlayer: (player: Player) => void;
}): JSX.Element {
  const [position, setPosition] = useState("RB");
  return (
    <div class="oth-byhand">
      <span>Not in the list?</span>
      <select
        aria-label="Position of the player added by name"
        value={position}
        onChange={(event) => setPosition(event.currentTarget.value)}
      >
        {POSITIONS.map((one) => (
          <option key={one}>{one}</option>
        ))}
      </select>
      <button
        type="button"
        class="ot-btn"
        onClick={() => props.onPlayer(byHand(props.name, position))}
      >
        Add “{props.name.trim()}”
      </button>
    </div>
  );
}

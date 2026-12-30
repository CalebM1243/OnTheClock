/** Three letters, Enter, done. A player already taken says who has him, and one the list
 * doesn't have is added by name. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { PlayerPic } from "../ui/PlayerPic";

import type { Player } from "./model";
import { byHand, type Listed, search } from "./players";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF", "LB", "DL", "DB"];

interface Option {
  readonly player: Listed;
  readonly taken: string | null;
}

/** The team that already has a player, or null. */
export type TakenBy = (playerId: string) => string | null;

const SHOWN = 6;
/** Taken players kept in a full list, so a name read out twice still says who has him. */
const TAKEN_SHOWN = 2;

/** The best known six by that name. Taken ones give way to those still to be had: late in
 * a draft every well-known Smith is gone, and the one just called is further down. */
function options(players: readonly Listed[], typed: string, takenBy: TakenBy): Option[] {
  const all = search(players, typed, players.length).map((player): Option => ({
    player,
    taken: takenBy(player.id),
  }));
  const free = all.filter((option) => option.taken === null).length;
  let takenLeft = Math.max(TAKEN_SHOWN, SHOWN - free);
  return all.filter((option) => option.taken === null || takenLeft-- > 0).slice(0, SHOWN);
}

/** The first one still to be had: what Enter takes before any arrow key. */
const firstFree = (found: readonly Option[]): number =>
  Math.max(
    0,
    found.findIndex((option) => option.taken === null),
  );

export function Search(props: {
  readonly takenBy: TakenBy;
  readonly players: readonly Listed[];
  readonly onPlayer: (player: Player) => void;
}): JSX.Element {
  const [typed, setTyped] = useState("");
  const [moved, setMoved] = useState<number | null>(null);
  const found = options(props.players, typed, props.takenBy);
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

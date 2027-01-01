/** Every player by name, as rows with pictures that the arrow keys walk. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardPlayer, PlanPlayer } from "../../core/api.gen";
import { PlayerMeta } from "../../ui/PlayerMeta";
import { PlayerPic } from "../../ui/PlayerPic";

const FOUND = 5;

/** Up and down walk the input and the rows under it; Escape goes back to the input. */
function walk(event: KeyboardEvent): void {
  const box = event.currentTarget as HTMLElement;
  const stops = [...box.querySelectorAll<HTMLElement>("input, button")];
  const at = stops.indexOf(document.activeElement as HTMLElement);
  const to =
    event.key === "ArrowDown"
      ? at + 1
      : event.key === "ArrowUp"
        ? at - 1
        : event.key === "Escape"
          ? 0
          : null;
  if (to === null || stops[to] === undefined) return;
  event.preventDefault();
  stops[to].focus();
}

export function Search(props: {
  readonly players: readonly BoardPlayer[];
  /** Who is in this round already. */
  readonly held: readonly PlanPlayer[];
  readonly title: string;
  readonly onAdd: (player: BoardPlayer) => void;
}): JSX.Element {
  const [typed, setTyped] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);
  const taken = new Set(props.held.map((p) => p.playerId));
  const wanted = typed.trim().toLowerCase();
  const found =
    wanted.length < 2
      ? []
      : props.players
          .filter((p) => !taken.has(p.playerId) && p.name.toLowerCase().includes(wanted))
          .slice(0, FOUND);
  const add = (player: BoardPlayer): void => {
    setTyped("");
    props.onAdd(player);
  };
  return (
    <div class="otbp-search" onKeyDown={walk}>
      <input
        ref={input}
        type="search"
        aria-label={`Add a player to ${props.title}`}
        placeholder="Add a player"
        value={typed}
        onInput={(e) => setTyped(e.currentTarget.value)}
      />
      {found.length > 0 && (
        <ul class="otbp-found">
          {found.map((player) => (
            <li key={player.playerId}>
              <button type="button" onClick={() => add(player)}>
                <PlayerPic player={player} source="sleeper" size="s" />
                <span>
                  <strong>{player.name}</strong>
                  <PlayerMeta player={player} />
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

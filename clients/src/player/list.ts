/**
 * The players around the one tapped: those of the list he stood in (your lineup, the free
 * players shown, a trade side), in the order on screen, for Previous and Next.
 */
import type { TapPlayer } from "./Tap";

/** What each drawn button opens, so a list can be read off the page at the tap. */
export const tappable = new WeakMap<Element, TapPlayer>();

const listOf = (from: Element): Element | null => from.closest("ol, ul, table");

export interface Around {
  readonly players: readonly TapPlayer[];
  /** The button for one of them, while the list is still on the page. */
  readonly button: (playerId: string) => HTMLElement | null;
}

export function around(from: HTMLElement): Around {
  const box = listOf(from);
  const buttons = (): HTMLElement[] => [
    ...(box?.querySelectorAll<HTMLElement>(".ot-tap[data-player]") ?? []),
  ];
  const players = new Map<string, TapPlayer>();
  for (const button of buttons()) {
    const player = tappable.get(button);
    if (player !== undefined && !players.has(player.playerId)) players.set(player.playerId, player);
  }
  return {
    players: [...players.values()],
    button: (id) => buttons().find((button) => button.dataset["player"] === id) ?? null,
  };
}

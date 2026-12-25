/** What the dynasty page already knows of a player, for the player view. */
import type { DynastyValuedPlayer } from "../core/api.gen";
import type { TapPlayer } from "../player/Tap";

export function tappedDynasty(
  player: DynastyValuedPlayer,
  players: readonly DynastyValuedPlayer[],
): TapPlayer {
  const better = players.filter(
    (p) => p.position === player.position && p.value > player.value,
  ).length;
  return {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team ?? null,
    facts: {
      tiles: [
        {
          name: "Value rank",
          value: `${player.position}${better + 1}`,
          under: `${player.place} overall`,
        },
        { name: "Dynasty value", value: player.value.toFixed(0) },
      ],
      ways: [{ label: "See the tier list", href: "/app/board/" }],
    },
  };
}

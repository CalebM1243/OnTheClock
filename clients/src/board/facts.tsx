/** What the Board knows of a player, for his view: here apart from the Board's rows, so a
 * League page can show the same without loading the Board. */
import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { Pick } from "../core/pick-order";
import type { Facts } from "../player/Tap";
import { AveragePickLine } from "./AveragePickLine";
import { changeText, positionRank, roundPick } from "./model";
import { standingOf } from "./standing";
import type { Auction } from "./views";

const NO_PICKS: readonly Pick[] = [];

/** A player's prices as written on his row: "$1" when the sheet names none. */
export function priceLine(auction: Auction, player: BoardPlayer): string {
  if (auction.prices !== null) return auction.prices.by.get(bareId(player.playerId))?.text ?? "$1";
  return auction.failed ? "" : "…";
}

export function noteFieldId(playerId: string): string {
  return `otb-note-${playerId.replace(/[^A-Za-z0-9_-]/g, "")}`;
}

/** What he goes for: his average pick, or in an auction his prices. */
function pickTile(
  player: BoardPlayer,
  board: BoardOut,
  move: string,
  auction: Auction | null,
): Facts["tiles"] {
  const under = move === "" ? undefined : move;
  if (auction !== null) {
    if (auction.prices === null) return [];
    return [{ name: "Price", value: priceLine(auction, player), under }];
  }
  if (player.adp === null || player.adp < 1) return [];
  return [{ name: "Avg pick", value: roundPick(player.adp, board.teams), under }];
}

/** How his average pick has moved, where the list shows one. */
function pickHistory(
  player: BoardPlayer,
  board: BoardOut,
  auction: Auction | null,
): Partial<Facts> {
  if (auction !== null || player.adp === null || player.adp < 1) return {};
  return {
    extra: (
      <AveragePickLine
        key={player.playerId}
        playerId={player.playerId}
        list={board.listField}
        teams={board.teams}
      />
    ),
  };
}

/** What the board already knows of him, for the player view. */
export function boardFacts(
  player: BoardPlayer,
  board: BoardOut,
  write: () => void,
  auction: Auction | null = null,
  picks: readonly Pick[] = NO_PICKS,
  compare: ((playerId: string) => void) | null = null,
): Facts {
  const move = changeText(player, board.adpDays);
  return {
    tiles: [
      {
        name: "Value rank",
        value: `${player.position ?? "No. "}${positionRank(player, board.players)}`,
        under: player.positionTier > 0 ? `tier ${player.positionTier}` : "out",
      },
      { name: "Projected", value: player.points.toFixed(0), under: "points" },
      ...pickTile(player, board, move, auction),
      ...(player.bye === null ? [] : [{ name: "Bye", value: `Week ${player.bye}` }]),
    ],
    ...pickHistory(player, board, auction),
    ways: [
      { label: "Write a note", run: write },
      ...(compare === null || board.players.length < 2
        ? []
        : [{ label: "Compare", run: () => compare(player.playerId) }]),
    ],
    standing: () =>
      standingOf(player, board.players, {
        teams: board.teams,
        auction: auction !== null,
        picks,
      }),
    open: (playerId) => {
      const other = board.players.find((p) => p.playerId === playerId);
      if (other === undefined) return null;
      // His note is written on his own row, where the list has drawn one.
      const edit = document
        .querySelector(`.ot-tap[data-player="${playerId.replace(/["\\]/g, "")}"]`)
        ?.closest("li")
        ?.querySelector<HTMLButtonElement>(".otb-edit");
      const writeHis = (): void => {
        if (edit?.getAttribute("aria-expanded") !== "true") edit?.click();
        setTimeout(() => document.getElementById(noteFieldId(playerId))?.focus(), 0);
      };
      const facts = boardFacts(other, board, writeHis, auction, picks, compare);
      // Without a row of his there is no note to write; he can still be compared.
      const ways = edit ? facts.ways : (facts.ways ?? []).slice(1);
      return { ...other, facts: { ...facts, ways: ways ?? [] } };
    },
  };
}

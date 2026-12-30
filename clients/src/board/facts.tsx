/** What the Board knows of a player, for his view: here apart from the Board's rows, so a
 * League page can show the same without loading the Board. */
import type { JSX } from "preact";
import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { bothPoints } from "../calls/calls";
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

/** The row's large number in an auction: the likely price, and under it the most worth
 * bidding. Both lines are there while the prices are on their way, so nothing moves. */
export function PriceTag(props: {
  readonly auction: Auction;
  readonly player: BoardPlayer;
}): JSX.Element {
  const { auction, player } = props;
  if (auction.prices === null)
    return (
      <span class="otb-pricetag">
        <span class="otb-valnum" aria-hidden="true">
          …
        </span>
        <span class="ot-sr">price on its way</span>
        <small aria-hidden="true">{"\u00a0"}</small>
      </span>
    );
  const found = auction.prices.by.get(bareId(player.playerId));
  const price = found?.price ?? 1;
  const most = found?.bidUpTo ?? 1;
  const words = `likely price $${price}` + (most > price ? `, worth up to $${most}` : "");
  return (
    <span class="otb-pricetag" title="Likely price, and the most worth bidding">
      <span class="ot-sr">{words}</span>
      <span class="otb-valnum" aria-hidden="true">
        ${price}
      </span>
      <small aria-hidden="true">{most > price ? `up to $${most}` : "\u00a0"}</small>
    </span>
  );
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
      {
        name: "Projected",
        value: player.points.toFixed(0),
        under:
          player.listedPoints === undefined
            ? "points"
            : `yours, listed ${player.listedPoints.toFixed(0)}`,
        ...(player.call === undefined ? {} : { alone: `yours ${bothPoints(player)}` }),
      },
      ...pickTile(player, board, move, auction),
      ...(player.bye === null ? [] : [{ name: "Bye", value: `Week ${player.bye}` }]),
    ],
    ...pickHistory(player, board, auction),
    since: true,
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
    by: (now) => {
      if (now === board) return null;
      const him = now.players.find((p) => p.playerId === player.playerId);
      return him === undefined ? null : boardFacts(him, now, write, auction, picks, compare);
    },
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

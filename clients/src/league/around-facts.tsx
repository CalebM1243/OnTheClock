/** Before the draft a player's view shows what the Board knows of him, with a star for My
 * list: the league has no numbers of its own yet. The scripts come once the list is up. */
import type { JSX, FunctionComponent } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { spotPicks, type Pick } from "../core/pick-order";
import type { TapPlayer } from "../player/Tap";
import type { Auction } from "../board/views";
import { sheetSettings, type LeagueSetup } from "../site/league-setup";
import type { AroundStarProps } from "./AroundStar";
import type { DraftDay, DraftDayAsk } from "./draft-day";

export type ViewFacts = (player: BoardPlayer) => TapPlayer;

type Ask = { readonly [K in "fetch" | "serverUrl" | "token"]: DraftDayAsk[K] };

type Code = typeof import("../board/facts");

function picksOf(setup: LeagueSetup): readonly Pick[] {
  const { teams, slot, linear, slots, auction } = setup;
  if (auction || slot === 0) return [];
  const rounds = Object.values(slots).reduce((sum, n) => sum + (n ?? 0), 0);
  return spotPicks(teams, rounds, slot, linear === true);
}

/** The auction's prices, read once; null outside an auction. */
function useAuction(ask: Ask, setup: LeagueSetup): Auction | null {
  const { fetch, serverUrl, token } = ask;
  const [found, setFound] = useState<Auction | null>(null);
  useEffect(() => {
    if (!setup.auction) return undefined;
    let live = true;
    const answered = (prices: Auction["prices"]): void => {
      if (live) setFound({ prices, failed: prices === null, words: "" });
    };
    void import("../board/prices")
      .then((code) =>
        code.loadPrices(fetch, serverUrl, token, { ...sheetSettings(setup), slot: 1 }),
      )
      .then(answered, () => answered(null));
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, setup]);
  return found;
}

/** The star, whose script comes when a view first opens. */
function LazyStar(props: AroundStarProps): JSX.Element | null {
  const [Part, setPart] = useState<FunctionComponent<AroundStarProps> | null>(null);
  useEffect(() => {
    void import("./AroundStar").then(
      (module) => setPart(() => module.AroundStar),
      () => undefined,
    );
  }, []);
  return Part === null ? null : <Part {...props} />;
}

export function useViewFacts(
  props: Ask & { readonly day: DraftDay },
  board: BoardOut | null,
  onMarked: AroundStarProps["onMarked"],
): ViewFacts | null {
  const [code, setCode] = useState<Code | null>(null);
  const { setup } = props.day;
  const auction = useAuction(props, setup);
  useEffect(() => {
    if (board === null) return;
    // Without it a view asks the league, as before.
    void import("../board/facts").then(setCode, () => undefined);
  }, [board]);
  if (code === null || board === null) return null;
  const picks = picksOf(setup);
  const view: ViewFacts = (player) => {
    const base = code.boardFacts(player, board, () => undefined, auction, picks);
    const star = (
      <LazyStar
        key={player.playerId}
        fetch={props.fetch}
        serverUrl={props.serverUrl}
        token={props.token}
        playerId={player.playerId}
        name={player.name}
        onMarked={onMarked}
      />
    );
    const open = (playerId: string): TapPlayer | null => {
      const other = board.players.find((p) => p.playerId === playerId);
      return other === undefined ? null : view(other);
    };
    // The tiles keep the number his row shows. How the average pick has moved stays on the
    // Board, so the Board's history line and the move under the tile are left out.
    const tiles = base.tiles.map((tile) =>
      tile.name === "Avg pick" || tile.name === "Price"
        ? { name: tile.name, value: tile.value }
        : tile,
    );
    const facts = { ...base, tiles, ways: [], extra: star, open, earlier: true };
    return { ...player, injury: null, bySleeperId: true, facts };
  };
  return view;
}

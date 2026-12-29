/** Before the draft a player's view shows what the Board knows of him, with a star for My
 * list and "Add to plan": the league has no numbers of its own yet. The scripts come once the list is up. */
import type { JSX, FunctionComponent } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { spotPicks, type Pick } from "../core/pick-order";
import type { TapPlayer } from "../player/Tap";
import type { Auction } from "../board/views";
import { sheetSettings, type LeagueSetup } from "../site/league-setup";
import type { AroundPlanProps } from "./AroundPlan";
import type { AroundStarProps } from "./AroundStar";
import type { DraftDayAsk } from "./draft-day";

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

/** "Add to plan", whose script comes when a view first opens. */
function LazyPlan(props: AroundPlanProps): JSX.Element | null {
  const [Part, setPart] = useState<FunctionComponent<AroundPlanProps> | null>(null);
  useEffect(() => {
    void import("./AroundPlan").then(
      (module) => setPart(() => module.AroundPlan),
      () => undefined,
    );
  }, []);
  return Part === null ? null : <Part {...props} />;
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
  props: Ask & { readonly day: { readonly setup: LeagueSetup } },
  board: BoardOut | null,
  /** Null: the tiles alone, for a page that keeps My list its own way (This or that). */
  onMarked: AroundStarProps["onMarked"] | null,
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
  const actions = (player: BoardPlayer): JSX.Element | undefined => {
    if (onMarked === null) return undefined;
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
    const server = { fetch: props.fetch, serverUrl: props.serverUrl, token: props.token };
    return (
      <>
        {star}
        <LazyPlan player={{ ...player, injury: null }} setup={setup} server={server} />
      </>
    );
  };
  const view: ViewFacts = (player) => {
    // This or that showed no average pick or price before, so its Details doesn't either.
    const read = onMarked === null ? { ...player, adp: null } : player;
    const paid = onMarked === null ? null : auction;
    const base = code.boardFacts(read, board, () => undefined, paid, picks);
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
    const extra = actions(player);
    const facts = { ...base, tiles, ways: [], extra, open, earlier: true };
    return { ...player, injury: null, bySleeperId: true, facts };
  };
  return view;
}

/** An auction's prices for every page that shows them (issue #3003): read as the cheat sheet
 * reads them, and the last ones for the same settings shown at once while the new ones come. */
import { createContext } from "preact";
import { useMemo } from "preact/hooks";

import type { Price, Prices } from "../board/prices";
import type { SheetFetch } from "../cheatsheet/load";
import type { SheetSettings } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { TextStore } from "../dashboard/remembered";
import { sheetSettings, type LeagueSetup } from "./league-setup";
import { useLast } from "./use-kept";

/** Yesterday's prices are still worth showing; last week's are not. */
const KEPT_MS = 48 * 3_600_000;

export interface PriceServer {
  readonly fetch: SheetFetch;
  readonly serverUrl: string;
  readonly token: string;
}

export interface ReadPrices {
  /** `null` while the first ones are on their way, or when there are none to show. */
  readonly prices: Prices | null;
  /** The newest couldn't be read. */
  readonly failed: boolean;
}

type Answer =
  | {
      readonly kind: "ok";
      readonly rows: readonly [string, Price][];
      readonly budget: number;
      readonly priced: Prices["priced"];
    }
  | { readonly kind: "problem" };

async function read(server: PriceServer, asked: string, own: boolean): Promise<Answer> {
  // A sheet we can't read counts as no prices too.
  try {
    const { loadPrices } = await import("../board/prices");
    const settings = JSON.parse(asked) as SheetSettings;
    const found = await loadPrices(server.fetch, server.serverUrl, server.token, settings, own);
    if (found === null) return { kind: "problem" };
    const { budget, priced } = found;
    return { kind: "ok", rows: [...found.by], budget, priced };
  } catch {
    return { kind: "problem" };
  }
}

/** The prices for this league; `null` outside an auction, where nothing is asked. */
export function usePrices(
  server: PriceServer,
  storage: TextStore,
  setup: LeagueSetup,
  /** Count the person's own calls (#3111), and read again when one changed. */
  own?: { readonly changed: number },
): ReadPrices | null {
  const { fetch, serverUrl, token } = server;
  // In an auction every team starts alike: the spot changes nothing.
  const asked = setup.auction ? JSON.stringify({ ...sheetSettings(setup), slot: 1 }) : null;
  const { loaded, kept } = useLast<Answer>({
    storage,
    token,
    what: "auction-prices",
    of: `${own === undefined ? "" : "own "}${asked ?? ""}`,
    keptFor: KEPT_MS,
    waiting: asked === null,
    read: () => read(server, asked ?? "", own !== undefined),
    again: [fetch, serverUrl, own?.changed],
  });
  return useMemo(() => {
    if (asked === null) return null;
    if (loaded?.kind !== "ok") return { prices: null, failed: loaded !== null };
    const { budget, priced } = loaded;
    const prices = { by: new Map(loaded.rows), budget, priced };
    return { prices, failed: kept.state === "lost" };
  }, [asked, loaded, kept.state]);
}

/** For pages that show a price a few components down; `null` outside an auction. */
export const PricesContext = createContext<ReadPrices | null>(null);

/** "$53" for this player; a player who isn't priced goes for $1. `null` while there is no
 * price to say. */
export function likely(read: ReadPrices | null, playerId: string): string | null {
  if (read === null || read.prices === null) return null;
  return `$${read.prices.by.get(bareId(playerId))?.price ?? 1}`;
}

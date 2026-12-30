/** The tier list's prices in an auction: the cheat sheet's, asked for with the same settings
 * and read the same way, so the two pages can't differ (#1541). Loaded only for an auction. */
import type { SheetSettings } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { loadSheetFromSettings, type SheetFetch } from "../cheatsheet/load";
import { pricedOf, type Priced } from "../cheatsheet/money-plan";
import { priceText, rowsOf } from "../cheatsheet/sheet";

export interface Price {
  readonly text: string;
  readonly price: number;
  /** The most worth bidding; the price itself when the sheet names none. */
  readonly bidUpTo: number;
}

export interface Prices {
  /** By bare player id; a player who isn't here goes for $1. */
  readonly by: ReadonlyMap<string, Price>;
  /** Each team's money, as the prices were made for it. */
  readonly budget: number;
  /** The same players as the cheat sheet's money plan has them, dearest first. */
  readonly priced: readonly Priced[];
}

/** `null` when they can't be read. */
export async function loadPrices(
  fetch: SheetFetch,
  baseUrl: string,
  token: string,
  settings: SheetSettings,
  /** Count the person's own calls on players. */
  own = false,
): Promise<Prices | null> {
  const sleep = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));
  const answer = await loadSheetFromSettings({ fetch, baseUrl, token, sleep }, settings, own);
  if (answer.kind !== "ok") return null;
  const { advice: served, board } = answer.value;
  const auction = served.advice.auction;
  if (auction === null) return null;
  const by = new Map<string, Price>();
  const rows = rowsOf(served, board);
  for (const row of rows) {
    if (row.price === null) continue;
    by.set(bareId(row.id), {
      text: priceText(row.price, row.bidUpTo),
      price: row.price,
      bidUpTo: row.bidUpTo ?? row.price,
    });
  }
  if (by.size === 0) return null;
  return { by, budget: auction.budgetLeft, priced: pricedOf(rows) };
}

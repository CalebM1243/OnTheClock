/** How a player of a roster is matched with a row of the page. Apart from `yours.ts`, so
 * the page does not carry that file's reading code. */
import { searchForm } from "../core/finder";

export interface Yours {
  /** Each player of the roster, as `keyOf` says them. */
  readonly keys: ReadonlySet<string>;
}

/** By name and club: ESPN and Yahoo number players their own way. */
export const keyOf = (player: { readonly name: string; readonly team: string | null }): string =>
  `${searchForm(player.name)}|${player.team ?? ""}`;

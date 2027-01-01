/**
 * What our own site and the extension say to each other to change an ESPN lineup (issue
 * #2010). The site can only name a change the server already holds: which players move is
 * never in a message, so nothing on a page can put a move of its own in.
 */
import type { OrderOut } from "./api.gen";
import { isRecord } from "./guards";

export const LINEUP_ORDER_MESSAGE = "handcuff-espn-lineup";

export type OrderReason = NonNullable<OrderOut["reason"]>;

export type SiteRequest =
  /** Is the extension here, signed in, and allowed to change a lineup? */
  | { readonly kind: typeof LINEUP_ORDER_MESSAGE; readonly action: "hello" }
  /** Open the extension's page with the box that allows it. */
  | { readonly kind: typeof LINEUP_ORDER_MESSAGE; readonly action: "allow" }
  | {
      readonly kind: typeof LINEUP_ORDER_MESSAGE;
      readonly action: "set";
      readonly leagueId: string;
      readonly order: string;
    };

export interface HelloReply {
  readonly signedIn: boolean;
  readonly allowed: boolean;
}

export type SetReply =
  | { readonly state: "done" }
  | { readonly state: "refused" | "unknown"; readonly reason: OrderReason }
  /** Nothing was looked at: the extension has other work, or isn't allowed or signed in. */
  | { readonly state: "busy" | "not-allowed" | "signed-out" };

/** A message from the site, or null for anything that isn't exactly one of ours. */
export function siteRequest(message: unknown): SiteRequest | null {
  if (!isRecord(message) || message.kind !== LINEUP_ORDER_MESSAGE) return null;
  const kind = LINEUP_ORDER_MESSAGE;
  if (message.action === "hello" || message.action === "allow") {
    return { kind, action: message.action };
  }
  const { leagueId, order } = message;
  if (message.action !== "set") return null;
  if (typeof leagueId !== "string" || !/^\d{1,12}$/.test(leagueId)) return null;
  if (typeof order !== "string" || !/^[A-Za-z0-9_-]{32}$/.test(order)) return null;
  return { kind, action: "set", leagueId, order };
}

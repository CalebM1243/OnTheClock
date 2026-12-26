/** Looking a name up past the first players of an auction's sheet (#1683): the live
 * channel sends only those, and the server holds the rest. */
import type { AuctionOption } from "./api.gen";
import { ask, unanswered } from "./ask";
import type { TagsFetch } from "./tags";

export const FIND_TIMEOUT_MS = 8000;

/** The shortest and longest name the server takes. */
export const FIND_FROM = 3;
export const FIND_TO = 60;

/** The rows for a typed name, or null when there was no answer to read. */
export type LookPast = (name: string) => Promise<readonly AuctionOption[] | null>;

export function readFound(value: unknown): AuctionOption[] | null {
  if (typeof value !== "object" || value === null) return null;
  const rows = (value as { rows?: unknown }).rows;
  if (!Array.isArray(rows) || rows.length > 8) return null;
  const good = rows.every((row: unknown) => {
    const option = row as Partial<AuctionOption> | null;
    return (
      typeof option?.playerId === "string" &&
      typeof option.name === "string" &&
      [option.worth, option.price, option.bidUpTo].every((n) => Number.isFinite(n))
    );
  });
  return good ? (rows as AuctionOption[]) : null;
}

/** Ask the server, for a Sleeper draft. Never throws. */
export async function findPast(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
  draftId: string,
  slot: number,
  name: string,
): Promise<AuctionOption[] | null> {
  const query = new URLSearchParams({ slot: String(slot), name: name.slice(0, FIND_TO) });
  const path = `/api/v1/sleeper/drafts/${encodeURIComponent(draftId)}/find?${query.toString()}`;
  const got = await ask(fetchFn, baseUrl, token, path, {}, FIND_TIMEOUT_MS, async (answer) =>
    answer.status === 200 ? readFound(await answer.json()) : null,
  );
  return unanswered(got) ? null : got;
}

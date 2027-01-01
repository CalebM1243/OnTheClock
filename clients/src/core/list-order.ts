/** The order a person put "My list" in (`/api/v1/board/notes/order`). Only ever a view: no
 * value, advice or pick reads it. */
import { ask, unanswered } from "./ask";
import { bareId } from "./player-id";
import { TAGS_PATH, TAGS_TIMEOUT_MS, fetchTags, type PlayerTag, type TagsFetch } from "./tags";

export const ORDER_PATH = `${TAGS_PATH}/order`;

/** The server's answer checked; `null` for anything else. */
export function readOrder(value: unknown): string[] | null {
  const players = (value as { players?: unknown } | null)?.players;
  return Array.isArray(players) && players.every((id) => typeof id === "string") ? players : null;
}

/** The items the order names, in its order, then the others as they came. */
export function inOrder<T>(
  items: readonly T[],
  order: readonly string[],
  idOf: (item: T) => string,
): T[] {
  const place = new Map(order.map((id, at) => [bareId(id), at]));
  const at = (item: T): number => place.get(bareId(idOf(item))) ?? order.length;
  return [...items].sort((a, b) => at(a) - at(b));
}

/** Each tag with its player's place, for "My list" in a draft. */
export function placed(tags: readonly PlayerTag[], order: readonly string[]): PlayerTag[] {
  const place = new Map(order.map((id, at) => [bareId(id), at]));
  return tags.map((tag) => {
    const at = place.get(bareId(tag.playerId));
    return at === undefined ? tag : { ...tag, place: at };
  });
}

/** The person's tags with their places. An order that can't be read leaves the list as it
 * comes; `null` when the tags can't be read. */
export async function fetchPlacedTags(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
  timeoutMs = TAGS_TIMEOUT_MS,
): Promise<PlayerTag[] | null> {
  const order = ask(fetchFn, baseUrl, token, ORDER_PATH, {}, timeoutMs, async (answer) =>
    answer.status === 200 ? readOrder(await answer.json()) : null,
  );
  const [tags, got] = await Promise.all([fetchTags(fetchFn, baseUrl, token, timeoutMs), order]);
  return tags === null ? null : placed(tags, unanswered(got) || got === null ? [] : got);
}

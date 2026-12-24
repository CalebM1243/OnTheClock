/**
 * The person's own tags and notes on players, from the prep board
 * (`GET /api/v1/board/notes`), for the live panel's badges. Read once when a draft is
 * opened: notes are written before the draft, not during it. Never throws; anything
 * that is not a list of notes gives `null`, and the panel then shows no badges.
 */
import { bareId } from "./player-id";

export type TagKind = "target" | "avoid" | "sleeper" | "watch";

export interface PlayerTag {
  readonly playerId: string;
  readonly tag: TagKind | null;
  readonly note: string;
}

export const TAG_KINDS: readonly TagKind[] = ["target", "avoid", "sleeper", "watch"];
export const TAG_WORDS: Readonly<Record<TagKind, string>> = {
  target: "Target",
  avoid: "Avoid",
  sleeper: "My bargain",
  watch: "Watch",
};
export const TAGS_PATH = "/api/v1/board/notes";
export const TAGS_TIMEOUT_MS = 10_000;
const MAX_TAGS = 400;
const MAX_NOTE = 500;

/** The part of `fetch` that is used. */
export type TagsFetch = (
  url: string,
  init: { headers: Record<string, string>; signal: AbortSignal },
) => Promise<{ readonly status: number; json(): Promise<unknown> }>;

/** Check the server's answer; keep only what the panel uses. */
export function readTags(value: unknown): PlayerTag[] | null {
  if (!Array.isArray(value) || value.length > MAX_TAGS) return null;
  const out: PlayerTag[] = [];
  for (const item of value) {
    if (typeof item !== "object" || item === null) return null;
    const { playerId, tag, note } = item as Record<string, unknown>;
    if (typeof playerId !== "string" || playerId.length > 64) return null;
    if (tag !== null && !(TAG_KINDS as readonly unknown[]).includes(tag)) return null;
    if (typeof note !== "string") return null;
    out.push({ playerId, tag: tag as TagKind | null, note: note.slice(0, MAX_NOTE) });
  }
  return out;
}

/** The notes by player id, as the panel looks them up. */
export function tagsById(tags: readonly PlayerTag[] | null): ReadonlyMap<string, PlayerTag> {
  return new Map((tags ?? []).map((t) => [t.playerId, t]));
}

/** The person's tag on a player, whichever way the id is spelled: our key
 * (`sleeper:9221`) or the bare id inside it (`9221`). An id with another prefix is only
 * matched as it is. */
export function tagOf(
  tags: ReadonlyMap<string, PlayerTag>,
  playerId: string,
): PlayerTag | undefined {
  return (
    tags.get(playerId) ??
    tags.get(bareId(playerId)) ??
    (playerId === bareId(playerId) ? tags.get(`sleeper:${playerId}`) : undefined)
  );
}

/** Ask the server for the person's notes; `null` if that didn't work. */
export async function fetchTags(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
  timeoutMs = TAGS_TIMEOUT_MS,
): Promise<PlayerTag[] | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (token !== "") headers.Authorization = `Bearer ${token}`;
    const answer = await fetchFn(`${baseUrl}${TAGS_PATH}`, { headers, signal: controller.signal });
    if (answer.status !== 200) return null;
    return readTags(await answer.json());
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

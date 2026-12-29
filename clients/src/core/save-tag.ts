/** Saving one of the person's tags (`PUT /api/v1/board/notes/<id>`), for the star beside a
 * player in a draft. Apart from `tags.ts`, which every Draft page loads at once: this is
 * only wanted once a draft is open. */
import { ask } from "./ask";
import { TAGS_PATH, TAGS_TIMEOUT_MS, type PlayerTag, type TagsFetch } from "./tags";

/** Save the person's tag on a player (`playerId` as `sleeper:<id>`); true once the server
 * has it. The note is not sent, so the server keeps the one it has, however old the copy
 * here is. A full notebook, a lost connection or a signed-out
 * session is false: the caller puts the star back as it was. */
export async function saveTag(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
  tag: PlayerTag,
  timeoutMs = TAGS_TIMEOUT_MS,
): Promise<boolean> {
  const path = `${TAGS_PATH}/${encodeURIComponent(tag.playerId)}`;
  const body = JSON.stringify({ tag: tag.tag });
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    { method: "PUT", body },
    timeoutMs,
    (answer) => answer.status === 200,
  );
  return got === true;
}

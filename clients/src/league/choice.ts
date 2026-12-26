/** A short mark of an access key (not the key): the "seen" note belongs to one account,
 * so another account in the same browser never reads it. */
export function seenMark(token: string): string {
  let hash = 5381;
  for (let i = 0; i < token.length; i += 1) {
    hash = ((hash * 33) ^ token.charCodeAt(i)) >>> 0;
  }
  return hash.toString(36);
}

/** A league or team name is kept and shown no longer than this. */
export const MAX_LEAGUE_NAME = 100;

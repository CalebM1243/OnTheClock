/** `fetch` that says when a read failed for a reason asking again may fix: no answer, too
 * many tries, or a 5xx. A league that isn't there, or no sign-in, is not that (#1548). */
export function watchedFetch(
  onFail: (() => void) | undefined,
): (url: string, init?: RequestInit) => Promise<Response> {
  return async (url, init) => {
    const answer = await fetch(url, init).catch((error: unknown) => {
      onFail?.();
      throw error;
    });
    if (answer.status === 429 || answer.status >= 500) onFail?.();
    return answer;
  };
}

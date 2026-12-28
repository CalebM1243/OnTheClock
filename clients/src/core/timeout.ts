export const BROWSER_TIMEOUT_MS = 20_000;

/** Give up on a browser call that never answers. */
export function withTimeout<T>(work: Promise<T>, ms = BROWSER_TIMEOUT_MS): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error("the browser didn't answer")), ms);
  });
  return Promise.race([work, late]).finally(() => clearTimeout(timer));
}

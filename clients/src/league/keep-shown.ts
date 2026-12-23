/**
 * A page that is already showing a good answer keeps it when the hosting turns out to be
 * off on the next try, and says so above it (the page is not emptied).
 */
import { SERVER_OFF } from "../core/host-answer";

type Answer = { readonly kind: string; readonly message?: string };

/** What to show after `next` came in while `shown` was on the page. `off` is true when
 * `shown` was kept because the server is switched off. */
export function keepWhenOff<T extends Answer>(
  shown: T | null,
  next: T,
): { readonly shown: T; readonly off: boolean } {
  if (shown?.kind === "ok" && next.kind === "problem" && next.message === SERVER_OFF) {
    return { shown, off: true };
  }
  return { shown: next, off: false };
}

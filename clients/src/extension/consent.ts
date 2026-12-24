/**
 * The person's agreement to what is read and sent (the settings page's first step).
 * Without it nothing goes to the server but its health and sign-in questions, and no
 * league is read from ESPN: the worker refuses every send through `serverFor`
 * (settings.ts), and the content scripts ask the worker before they read.
 */
export const CONSENT_KEY = "consent";
/** Raise this when something new is read or sent: everyone is then asked again. The
 * test `consent.test.ts` holds the list of server routes beside it. */
export const CONSENT_VERSION = 1;
export const CONSENT_MESSAGE = "ontheclock-consent";
export const AGREE_FIRST = "One step left: see what it reads and agree.";
export const AGREE_LABEL = "See what it reads";
/** How often a page that is waiting asks again. */
export const ASK_AGAIN_MS = 2_000;

interface Store {
  get(keys: string[]): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
}

/** Whether what is kept under `CONSENT_KEY` is an agreement to the current version. */
export function hasAgreed(kept: unknown): boolean {
  return (kept as { version?: unknown } | null | undefined)?.version === CONSENT_VERSION;
}

export async function agreed(store: Store): Promise<boolean> {
  return hasAgreed((await store.get([CONSENT_KEY]))[CONSENT_KEY]);
}

export function agree(store: Store, at: number): Promise<void> {
  return store.set({ [CONSENT_KEY]: { version: CONSENT_VERSION, at } });
}

export function withdraw(store: Store): Promise<void> {
  return store.set({ [CONSENT_KEY]: null });
}

/** What a content script sends the worker: has the person agreed, or show them the step. */
export interface ConsentRequest {
  readonly kind: typeof CONSENT_MESSAGE;
  readonly action: "ask" | "open";
}

export function consentMessage(message: unknown): ConsentRequest | null {
  const v = message as { kind?: unknown; action?: unknown } | null | undefined;
  if (v?.kind !== CONSENT_MESSAGE || (v.action !== "ask" && v.action !== "open")) return null;
  return v as ConsentRequest;
}

/** The content script's question to the worker. No answer (the extension was reloaded
 * under the page) counts as no. */
export async function askAgreed(
  send: (request: ConsentRequest) => Promise<unknown>,
): Promise<boolean> {
  try {
    const answer = await send({ kind: CONSENT_MESSAGE, action: "ask" });
    return (answer as { agreed?: unknown } | undefined)?.agreed === true;
  } catch {
    return false;
  }
}

/** Run `start` once the person has agreed, at once if they already have. Until then
 * `waiting` is called after each look, so the page can say what is left to do. */
export async function whenAgreed(deps: {
  readonly ask: () => Promise<boolean>;
  readonly start: () => void;
  readonly waiting: () => void;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
}): Promise<void> {
  if (await deps.ask()) {
    deps.start();
    return;
  }
  deps.waiting();
  deps.setTimeout(() => void whenAgreed(deps), ASK_AGAIN_MS);
}

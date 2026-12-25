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

/** Said in ESPN's pages when the worker running is one from before an update: Chrome can
 * keep it when a hand-installed folder is replaced while Chrome is closed. It knows nothing
 * of agreeing, and can't open the settings page either. */
export const UPDATED_TEXT =
  "Handcuff was updated: press its round arrow on chrome://extensions, then reload this page.";

/** "old": a worker answered nothing at all, so it is from before this page's version. */
export type Consent = boolean | "old";

/** The content script's question to the worker. A question that fails (the extension was
 * reloaded under the page) counts as no. */
export async function askConsent(
  send: (request: ConsentRequest) => Promise<unknown>,
): Promise<Consent> {
  try {
    const answer = await send({ kind: CONSENT_MESSAGE, action: "ask" });
    if (answer === undefined) return "old";
    return (
      typeof answer === "object" && answer !== null && "agreed" in answer && answer.agreed === true
    );
  } catch {
    return false;
  }
}

/** `askConsent` as a plain yes or no. */
export async function askAgreed(
  send: (request: ConsentRequest) => Promise<unknown>,
): Promise<boolean> {
  return (await askConsent(send)) === true;
}

/** Run `start` once the person has agreed, at once if they already have. Until then
 * `waiting` is called after each look, so the page can say what is left to do. */
export async function whenAgreed(deps: {
  readonly ask: () => Promise<Consent>;
  readonly start: () => void;
  readonly waiting: (old: boolean) => void;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
}): Promise<void> {
  const answer = await deps.ask();
  if (answer === true) {
    deps.start();
    return;
  }
  deps.waiting(answer === "old");
  deps.setTimeout(() => void whenAgreed(deps), ASK_AGAIN_MS);
}

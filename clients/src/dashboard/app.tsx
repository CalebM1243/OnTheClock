/**
 * The dashboard: the same panel as the overlay, as a web page, for a phone or any
 * browser without the extension. The person gives it a draft (its link or number)
 * and, if the server wants one, the access token; it then holds the live channel
 * itself.
 *
 * It is meant to be served by the backend, so the server is the page's own origin
 * and nothing is asked across origins. What it remembers (the token, the last
 * draft, the team per draft) is kept in this browser's local storage, on this
 * device only.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { Presence } from "../core/api.gen";
import { ChannelClient, type ChannelOptions } from "../core/channel";
import type { Hello } from "../core/messages";
import { sayPresence, type FetchLike } from "../core/presence";
import { checkServerUrl } from "../core/server-url";
import { draftIdFromInput } from "../core/sleeper";
import { DraftStore } from "../core/state";
import { LivePanel } from "../ui/LivePanel";
import { Logo } from "../ui/Panel";

/** The least of `localStorage` that is used; tests pass their own. */
export interface TextStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface Remembered {
  readonly token: string;
  readonly draftId: string | null;
  readonly slots: Readonly<Record<string, number>>;
}

const KEY = "ontheclock.dashboard.v1";
const MAX_DRAFTS = 50;
export const PLAYERS_PER_REPORT = 150;
export const OPTIONS_PER_ADVICE = 40;

/** Read what was remembered. Anything that is not what we wrote is dropped: local
 * storage can hold whatever an earlier version, or anyone at this browser, put there. */
export function loadRemembered(store: TextStore): Remembered {
  const empty: Remembered = { token: "", draftId: null, slots: {} };
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(KEY) ?? "null");
  } catch {
    return empty;
  }
  if (typeof raw !== "object" || raw === null) return empty;
  const value = raw as Record<string, unknown>;
  return {
    token: typeof value.token === "string" && value.token.length <= 512 ? value.token : "",
    draftId: typeof value.draftId === "string" ? draftIdFromInput(value.draftId) : null,
    slots: rememberedSlots(value.slots),
  };
}

/** The team chosen per draft, as remembered: only real draft ids and board columns. */
function rememberedSlots(raw: unknown): Record<string, number> {
  const slots: Record<string, number> = {};
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return slots;
  for (const [draftId, slot] of Object.entries(raw)) {
    if (
      draftIdFromInput(draftId) === draftId &&
      Number.isInteger(slot) &&
      slot >= 1 &&
      slot <= 64
    ) {
      slots[draftId] = slot as number;
    }
  }
  return slots;
}

export function saveRemembered(store: TextStore, remembered: Remembered): void {
  const slots = Object.fromEntries(Object.entries(remembered.slots).slice(-MAX_DRAFTS));
  try {
    store.setItem(KEY, JSON.stringify({ ...remembered, slots }));
  } catch {
    // Private browsing or a full store: the page works, it just forgets.
  }
}

export interface ClientLike {
  start(): void;
  retry(): void;
  stop(): void;
}

export interface AppProps {
  /** The server: the page's own origin when the backend serves it. */
  readonly serverUrl: string;
  readonly storage: TextStore;
  /** A draft named in the page's address (`?draft=`), if any. */
  readonly draftFromAddress?: string | null;
  readonly createClient?: (options: ChannelOptions) => ClientLike;
  /** For the person's word on who makes a team's picks; the browser's by default. */
  readonly fetch?: FetchLike;
}

/** Send the person's word on the team in `slot` and put the answer in `store`,
 * unless the page has moved on to another draft or team (`current()` is false). */
function sendPresence(
  props: AppProps,
  store: DraftStore,
  where: { readonly draftId: string; readonly token: string; readonly current: () => boolean },
  slot: number,
  presence: Presence,
): void {
  // One word at a time, so the answers cannot come back out of order.
  if (store.state.saying !== null) return;
  const checked = checkServerUrl(props.serverUrl);
  if (!checked.ok) {
    store.dispatch({ kind: "sayFailed", detail: checked.problem });
    return;
  }
  store.dispatch({ kind: "saying", slot });
  const deps = {
    fetch: props.fetch ?? ((url, init) => fetch(url, { ...init, credentials: "omit" })),
    baseUrl: checked.url,
    token: where.token,
    setTimeout: (callback: () => void, ms: number): unknown => setTimeout(callback, ms),
    clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  } satisfies Parameters<typeof sayPresence>[0];
  void sayPresence(deps, where.draftId, slot, presence).then((result) => {
    if (!where.current()) return;
    store.dispatch(
      result.ok
        ? { kind: "said", teams: result.teams }
        : { kind: "sayFailed", detail: result.detail },
    );
  });
}

function Setup(props: {
  readonly remembered: Remembered;
  readonly onGo: (draftId: string, token: string) => void;
}): JSX.Element {
  const [draft, setDraft] = useState(props.remembered.draftId ?? "");
  const [token, setToken] = useState(props.remembered.token);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      class="otd-setup"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        const draftId = draftIdFromInput(draft);
        if (draftId === null) {
          setProblem("That is not a Sleeper draft. Paste the draft's link, or its number.");
          return;
        }
        if (token.trim().length > 512) {
          setProblem("That token is too long to be right.");
          return;
        }
        props.onGo(draftId, token.trim());
      }}
    >
      <h1>
        <Logo size={28} />
        OnTheClock
      </h1>
      <p>Follow a Sleeper draft from this device: who to take, and who will still be there.</p>
      <label>
        Draft link or number
        <input
          name="draft"
          value={draft}
          onInput={(event) => setDraft(event.currentTarget.value)}
          placeholder="https://sleeper.com/draft/nfl/…"
          inputMode="url"
          autocomplete="off"
          autocapitalize="off"
          spellcheck={false}
        />
      </label>
      <label>
        Access token
        <input
          name="token"
          type="password"
          value={token}
          onInput={(event) => setToken(event.currentTarget.value)}
          autocomplete="off"
          spellcheck={false}
        />
        <small>The server's API token. It stays on this device.</small>
      </label>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      <button type="submit">Follow the draft</button>
    </form>
  );
}

/** What the dashboard asks of the server: with a team, its report and advice too. */
function helloFor(token: string, slot: number | null): Hello {
  return slot === null
    ? { token }
    : { token, slot, top: PLAYERS_PER_REPORT, advice: true, adviceTop: OPTIONS_PER_ADVICE };
}

/** A channel client for `options`, not started; or null, with the reason given to
 * `store` as a stopped status, when this page may not or cannot make one. */
function openChannel(
  store: DraftStore,
  options: ChannelOptions,
  createClient: AppProps["createClient"],
): ClientLike | null {
  const stopped = (detail: string): null => {
    store.dispatch({
      kind: "status",
      status: { phase: "stopped", reason: "unconfigured", detail },
    });
    return null;
  };
  // As in the extension: the token goes in the hello, so it is only ever sent over
  // https (or to this computer). A page opened over plain http on a network says
  // so and connects nowhere.
  if (!checkServerUrl(options.baseUrl).ok) {
    return stopped("This page must be opened over https:// to keep the token private.");
  }
  try {
    return (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
  } catch (error) {
    return stopped(error instanceof Error ? error.message : "");
  }
}

export function App(props: AppProps): JSX.Element {
  const store = useMemo(() => new DraftStore(), []);
  // A draft named in the address, if it is one: nonsense there is as good as nothing.
  const named = useMemo(
    () => (props.draftFromAddress ? draftIdFromInput(props.draftFromAddress) : null),
    [props.draftFromAddress],
  );
  const [remembered, setRemembered] = useState(() => {
    const loaded = loadRemembered(props.storage);
    return named === null ? loaded : { ...loaded, draftId: named };
  });
  // Following starts by itself only for a draft named in the address: a link someone
  // was sent should just work. Otherwise the person presses the button.
  const [following, setFollowing] = useState(named !== null);
  const [client, setClient] = useState<ClientLike | null>(null);
  // Counts channels opened, so an answer about an earlier draft or team is dropped.
  const opened = useRef(0);
  const draftId = remembered.draftId;
  const slot = draftId === null ? null : (remembered.slots[draftId] ?? null);

  const update = (next: Remembered): void => {
    setRemembered(next);
    saveRemembered(props.storage, next);
  };

  useEffect(() => {
    if (!following || draftId === null) return undefined;
    opened.current += 1;
    store.dispatch({ kind: "reset" });
    const made = openChannel(
      store,
      {
        baseUrl: props.serverUrl,
        draftId,
        hello: helloFor(remembered.token, slot),
        onStatus: (status) => store.dispatch({ kind: "status", status }),
        onMessage: (message) => store.dispatch({ kind: "message", message }),
      },
      props.createClient,
    );
    if (made === null) return undefined;
    setClient(made);
    made.start();
    return () => {
      made.stop();
      setClient(null);
    };
  }, [following, draftId, slot, remembered.token, props.serverUrl, props.createClient, store]);

  if (!following || draftId === null) {
    return (
      <Setup
        remembered={remembered}
        onGo={(nextDraft, token) => {
          update({ ...remembered, draftId: nextDraft, token });
          setFollowing(true);
        }}
      />
    );
  }
  return (
    <LivePanel
      store={store}
      slot={slot}
      onChooseSlot={(chosen) => {
        if (chosen === slot) return;
        // What is held is another team's (or no team's): drop it now, not a frame later.
        store.dispatch({ kind: "reset" });
        // The newest choice goes last, so the oldest drafts are the ones forgotten.
        const { [draftId]: _old, ...others } = remembered.slots;
        update({ ...remembered, slots: { ...others, [draftId]: chosen } });
      }}
      onSayPresence={(team, presence) => {
        const ticket = opened.current;
        const where = {
          draftId,
          token: remembered.token,
          current: () => opened.current === ticket,
        };
        sendPresence(props, store, where, team, presence);
      }}
      onRetry={() => client?.retry()}
      onOpenSettings={() => setFollowing(false)}
    />
  );
}

/**
 * The note on an ESPN league page that says whether Handcuff read the league, and the
 * resend when the person signs in after opening it (issue #952).
 *
 * - `LeagueReader` (espn-league.ts) says how each read ended as a {@link NoteKind}.
 * - `LeagueNotes` turns that into the note the page shows (`SharePanel.setNote`). A
 *   problem shows each time the page is opened until it is closed there; "sent" shows
 *   once per league and season, which only the worker can say (content scripts can't
 *   read `chrome.storage.local`, where the token is), so it is asked for in a message.
 * - The worker keeps a port to each open league page and tells it when the settings gain
 *   a sign-in (`signedInChange`); the reader then reads once more (`LeagueReader.signedIn`).
 *
 * Text only, no ids, names or tokens; nothing here talks to ESPN.
 */
import { SERVER_OFF, SERVER_OFF_RESULT } from "../core/host-answer";
import { AGREE_FIRST, AGREE_LABEL } from "./consent";
import { SIGN_IN_FIRST, type KeyValueStore } from "./settings";

export type NoteKind =
  | "sent"
  | "agree"
  | "updated"
  | "last-season"
  | "signin"
  | "ended"
  | "espn"
  | "not-yours"
  | "unreachable"
  | "off";

/** What the worker's answer to the waivers send means for the person: null when there is
 * nothing to say (not one of the worker's own answers, a finished season's 409, a 413, 422
 * or 500). Only a server that can't be reached (or a gateway error, 502 to 504) is
 * "unreachable"; the history is still read after any other answer. */
export function classifySend(result: string): NoteKind | null {
  if (!result.startsWith("waivers: ")) return null;
  if (result.startsWith("waivers: sent ")) return "sent";
  if (result.includes(AGREE_FIRST)) return "agree";
  if (result.endsWith("this is last season's page")) return "last-season";
  if (result.includes(SIGN_IN_FIRST)) return "signin";
  // A key or sign-in was sent and refused: it ran out, or was signed out elsewhere (#1619).
  if (/server answered 40[13]$/.test(result)) return "ended";
  if (result.endsWith(SERVER_OFF_RESULT)) return "off";
  if (result.endsWith("couldn't reach the server") || /server answered 50[234]$/.test(result)) {
    return "unreachable";
  }
  return null;
}

/** Only these can be mended by reading again (the others wait for the person). */
export function retryable(kind: NoteKind | null): boolean {
  return kind === "signin" || kind === "ended" || kind === "unreachable" || kind === "off";
}

export type NoteAction = "settings" | "sign-in" | "league" | "keep" | "board";

export interface NoteView {
  readonly kind: NoteKind;
  readonly title: string;
  readonly lines: readonly string[];
  readonly action: { readonly label: string; readonly run: NoteAction } | null;
  /** A second button, shown before the action (the offer to keep the league current). */
  readonly offer?: { readonly label: string; readonly run: NoteAction };
}

export const NOTE_TEXT: Record<NoteKind, Omit<NoteView, "kind">> = {
  sent: {
    title: "Handcuff has this league",
    lines: ["Read just now. It stays up to date while Chrome is open."],
    action: { label: "See this week's lineup", run: "league" },
  },
  agree: {
    title: "One step left",
    lines: ["See what Handcuff reads, and agree, before it reads this league."],
    action: { label: AGREE_LABEL, run: "settings" },
  },
  updated: {
    title: "Handcuff was updated",
    lines: ["Press its round arrow on chrome://extensions, then reload this page."],
    action: null,
  },
  "last-season": {
    title: "This is last season's page",
    lines: ["We keep showing this season."],
    action: { label: "See this week's lineup", run: "league" },
  },
  signin: {
    title: "Handcuff can't read this league yet",
    lines: ["Sign in to Handcuff so it can read this league."],
    action: { label: "Open Handcuff's settings", run: "settings" },
  },
  ended: {
    title: "Handcuff can't read this league any more",
    lines: ["Sign in again or enter a new key, and this league is sent."],
    action: { label: "Open Handcuff's settings", run: "sign-in" },
  },
  espn: {
    title: "ESPN didn't let Handcuff in",
    lines: ["Log in to ESPN, then reload this page."],
    action: null,
  },
  "not-yours": {
    title: "Nothing to show for this league",
    lines: ["None of this league's teams is yours, so there is nothing to show."],
    action: null,
  },
  unreachable: {
    title: "Handcuff couldn't be reached",
    lines: ["Couldn't reach Handcuff. It will try again by itself."],
    action: null,
  },
  off: {
    title: "Handcuff's server is off",
    lines: [SERVER_OFF],
    action: null,
  },
};

/** The note for `kind`. Before the league's draft the "sent" note leads to the Board's
 * "Get ready" list, not to this week's lineup (which says the draft hasn't happened). */
export function noteView(kind: NoteKind, drafted: boolean | null = null): NoteView {
  const view = { kind, ...NOTE_TEXT[kind] };
  return kind === "sent" && drafted === false
    ? { ...view, action: { label: "Get ready for your draft", run: "board" } }
    : view;
}

export const ONLY_WHEN_OPEN = "Read just now. It is read again when you open it on ESPN.";
export const KEEP_LABEL = "Keep this league up to date when ESPN isn't open";

/** The "sent" note. `away`: the worker may read the league with no ESPN tab open. */
export function sentView(answer: NoteAnswer, drafted: boolean | null = null): NoteView {
  const view = noteView("sent", drafted);
  if (answer.away !== false) return view;
  return {
    ...view,
    lines: [ONLY_WHEN_OPEN],
    ...(answer.offer === true ? { offer: { label: KEEP_LABEL, run: "keep" } } : {}),
  };
}

// ---- messages between the page and the worker ----

export const NOTE_MESSAGE = "ontheclock-espn-note";
/** The port a league page keeps open so the worker can say "signed in". */
export const LEAGUE_PORT_NAME = "ontheclock-espn-league-page";
/** What the worker sends down that port. */
export const SIGNED_IN = "signed-in";
/** In `chrome.storage.session`: how many sign-ins the worker has seen. A page that holds a
 * port only while a read is failing compares it with the count it last saw, so a sign-in
 * made while the worker was stopped is not lost. */
export const SIGN_IN_COUNT_KEY = "espnSignInCount";

export type NoteRequest = {
  readonly kind: typeof NOTE_MESSAGE;
  readonly action:
    "first-time" | "open-settings" | "sign-in" | "open-league" | "keep-current" | "open-board";
  readonly leagueId: string;
  readonly season: number;
};
export type NoteAnswer = {
  readonly first: boolean;
  /** Whether Handcuff may read the league with no ESPN tab open (absent: it may). */
  readonly away?: boolean;
  /** Offer that now (asked only once). */
  readonly offer?: boolean;
};

/** A request from a league page, if it is one. */
export function noteMessage(message: unknown): NoteRequest | null {
  if (typeof message !== "object" || message === null) return null;
  const v = message as Record<string, unknown>;
  if (v.kind !== NOTE_MESSAGE) return null;
  const actions = [
    "first-time",
    "open-settings",
    "sign-in",
    "open-league",
    "keep-current",
    "open-board",
  ];
  if (typeof v.action !== "string" || !actions.includes(v.action)) return null;
  if (typeof v.leagueId !== "string" || !/^\d{1,12}$/.test(v.leagueId)) return null;
  if (!Number.isInteger(v.season) || (v.season as number) < 2000 || (v.season as number) > 2100) {
    return null;
  }
  return v as unknown as NoteRequest;
}

// ---- what the worker keeps: which leagues already showed "sent" ----

export const SEEN_KEY = "espnLeagueNoteSeen";
const MAX_SEEN = 100;
let queue: Promise<unknown> = Promise.resolve();

/** True the first time for this league and season (and keeps that), false after.
 * One at a time, so two pages of a league can't both be first. */
export function firstTime(
  store: KeyValueStore,
  leagueId: string,
  season: number,
): Promise<boolean> {
  const run = async (): Promise<boolean> => {
    const key = `${leagueId}:${season}`;
    const raw = (await store.get([SEEN_KEY]))[SEEN_KEY];
    const seen = Array.isArray(raw) ? raw.filter((v): v is string => typeof v === "string") : [];
    if (seen.includes(key)) return false;
    await store.set({ [SEEN_KEY]: [...seen, key].slice(-MAX_SEEN) });
    return true;
  };
  const next = queue.then(run, run);
  queue = next.catch(() => undefined);
  return next;
}

/** Forget which leagues showed "sent" (when the person signs out). */
export function forgetSeen(store: KeyValueStore): Promise<void> {
  const run = () => store.set({ [SEEN_KEY]: [] });
  const next = queue.then(run, run);
  queue = next.catch(() => undefined);
  return next;
}

/** A change in `chrome.storage` that is a sign-in: a token (or a first one) where there
 * was another or none. The same key saved again, a sign-out and other settings are not. */
export function signedInChange(
  changes: Record<string, { oldValue?: unknown; newValue?: unknown }>,
  area: string,
): boolean {
  if (area !== "local") return false;
  const token = changes.token;
  if (token === undefined) return false;
  const after = typeof token.newValue === "string" ? token.newValue.trim() : "";
  const before = typeof token.oldValue === "string" ? token.oldValue.trim() : "";
  return after !== "" && after !== before;
}

// ---- the page side ----

export interface WatchPort {
  onMessage(callback: (message: unknown) => void): void;
  onDisconnect(callback: () => void): void;
  disconnect(): void;
}

/** What the worker sends down the port: the sign-in count. */
export function signInCountOf(message: unknown): number | null {
  if (typeof message !== "object" || message === null) return null;
  const v = message as { kind?: unknown; count?: unknown };
  return v.kind === SIGNED_IN && Number.isInteger(v.count) ? (v.count as number) : null;
}

/**
 * Hears about sign-ins for a league page. The port to the worker is open only while a read
 * is failing for lack of a sign-in or a server (otherwise an idle page would wake the worker
 * again and again). The worker says its sign-in count on every connection; the page reads
 * again when the count is not the one it last saw, so a sign-in made while the worker was
 * stopped, or before the port was open, is not lost, and one bad key can't loop.
 */
export class SignInWatch {
  private seen: number | null = null;
  private port: WatchPort | null = null;

  constructor(
    private readonly deps: {
      readonly connect: () => WatchPort | null;
      readonly onSignedIn: () => void;
    },
  ) {}

  /** Connect now if no port is open. The first connection only learns the count. */
  open(): void {
    if (this.port !== null) return;
    const port = this.deps.connect();
    if (port === null) return;
    this.port = port;
    port.onMessage((message) => {
      const count = signInCountOf(message);
      if (count === null) return;
      const changed = this.seen !== null && count !== this.seen;
      this.seen = count;
      if (changed) this.deps.onSignedIn();
    });
    port.onDisconnect(() => {
      if (this.port === port) this.port = null;
    });
  }

  /** Let go of the port (the read is fine, nothing to wait for). */
  close(): void {
    const port = this.port;
    this.port = null;
    port?.disconnect();
  }
}

export interface NotePanel {
  /** Show a note (null: none). `onClose` is called when the person closes it. */
  setNote(
    view: NoteView | null,
    handlers: { run: (a: NoteAction) => void; close: () => void },
  ): void;
}

export interface LeagueNotesDeps {
  readonly panel: NotePanel;
  readonly ask: (request: NoteRequest) => Promise<NoteAnswer | undefined>;
}

const OPEN: Record<NoteAction, NoteRequest["action"]> = {
  settings: "open-settings",
  "sign-in": "sign-in",
  league: "open-league",
  keep: "keep-current",
  board: "open-board",
};

export class LeagueNotes {
  /** Leagues whose problem note was closed on this page. */
  private readonly closed = new Set<string>();
  /** The newest report, so a slow answer can't replace a newer note. */
  private latest = 0;

  constructor(private readonly deps: LeagueNotesDeps) {}

  /** The kind of note on the page now (null: none, or "sent" already left alone). */
  private shown: NoteKind | null = null;

  /** A read of the league ended as `kind` (null: nothing to say, which also takes away a
   * problem note an earlier read left). */
  async reported(
    leagueId: string,
    season: number,
    kind: NoteKind | null,
    drafted: boolean | null = null,
  ): Promise<void> {
    const mine = (this.latest += 1);
    if (kind === null) {
      if (this.shown !== null && this.shown !== "sent") this.show(null, undefined);
      return;
    }
    const handlers = {
      run: (action: NoteAction) => void this.run(action, leagueId, season),
      close: () => {
        if (kind !== "sent") this.closed.add(leagueId);
        this.show(null, handlers);
      },
    };
    if (kind === "sent") {
      const answer = await this.deps
        .ask(this.request("first-time", leagueId, season))
        .catch(() => undefined);
      if (mine !== this.latest) return;
      this.show(answer?.first === true ? sentView(answer, drafted) : null, handlers);
      return;
    }
    if (this.closed.has(leagueId)) return;
    this.show(noteView(kind), handlers);
  }

  private show(
    view: NoteView | null,
    handlers: { run: (a: NoteAction) => void; close: () => void } | undefined,
  ): void {
    this.shown = view?.kind ?? null;
    this.deps.panel.setNote(view, handlers ?? { run: () => undefined, close: () => undefined });
  }

  private request(action: NoteRequest["action"], leagueId: string, season: number): NoteRequest {
    return { kind: NOTE_MESSAGE, action, leagueId, season };
  }

  private async run(action: NoteAction, leagueId: string, season: number): Promise<void> {
    try {
      await this.deps.ask(this.request(OPEN[action], leagueId, season));
    } catch {
      // The extension was reloaded under this page: nothing to open.
    }
  }
}

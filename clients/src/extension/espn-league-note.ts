/**
 * The note on an ESPN league page that says whether OnTheClock read the league, and the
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
import { SIGN_IN_FIRST, type KeyValueStore } from "./settings";

export type NoteKind = "sent" | "signin" | "espn" | "not-yours" | "unreachable";

/** What the worker's answer to the waivers send means for the person: null when it is
 * not one of the worker's own answers (every one of those starts with "waivers: "). */
export function classifySend(result: string): NoteKind | null {
  if (!result.startsWith("waivers: ")) return null;
  if (result.startsWith("waivers: sent ")) return "sent";
  if (result.includes(SIGN_IN_FIRST) || /server answered 40[13]$/.test(result)) return "signin";
  return "unreachable";
}

/** The note cannot be fixed by reading again until the person acts; these two can. */
export function retryable(kind: NoteKind | null): boolean {
  return kind === "signin" || kind === "unreachable";
}

export type NoteAction = "settings" | "league";

export interface NoteView {
  readonly kind: NoteKind;
  readonly title: string;
  readonly lines: readonly string[];
  readonly action: { readonly label: string; readonly run: NoteAction } | null;
}

export const NOTE_TEXT: Record<NoteKind, Omit<NoteView, "kind">> = {
  sent: {
    title: "OnTheClock has this league",
    lines: ["Read just now. It stays up to date while Chrome is open."],
    action: { label: "See this week's lineup", run: "league" },
  },
  signin: {
    title: "OnTheClock can't read this league yet",
    lines: ["Sign in to OnTheClock so it can read this league."],
    action: { label: "Open OnTheClock's settings", run: "settings" },
  },
  espn: {
    title: "ESPN didn't let OnTheClock in",
    lines: ["Log in to ESPN, then reload this page."],
    action: null,
  },
  "not-yours": {
    title: "Nothing to show for this league",
    lines: ["None of this league's teams is yours, so there is nothing to show."],
    action: null,
  },
  unreachable: {
    title: "OnTheClock couldn't be reached",
    lines: ["Couldn't reach OnTheClock. It will try again by itself."],
    action: null,
  },
};

export function noteView(kind: NoteKind): NoteView {
  return { kind, ...NOTE_TEXT[kind] };
}

// ---- messages between the page and the worker ----

export const NOTE_MESSAGE = "ontheclock-espn-note";
/** The port a league page keeps open so the worker can say "signed in". */
export const LEAGUE_PORT_NAME = "ontheclock-espn-league-page";
/** What the worker sends down that port. */
export const SIGNED_IN = "signed-in";

export type NoteRequest = {
  readonly kind: typeof NOTE_MESSAGE;
  readonly action: "first-time" | "open-settings" | "open-league";
  readonly leagueId: string;
  readonly season: number;
};
export type NoteAnswer = { readonly first: boolean };

/** A request from a league page, if it is one. */
export function noteMessage(message: unknown): NoteRequest | null {
  if (typeof message !== "object" || message === null) return null;
  const v = message as Record<string, unknown>;
  if (v.kind !== NOTE_MESSAGE) return null;
  if (v.action !== "first-time" && v.action !== "open-settings" && v.action !== "open-league") {
    return null;
  }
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

export class LeagueNotes {
  /** Leagues whose problem note was closed on this page. */
  private readonly closed = new Set<string>();
  /** The newest report, so a slow answer can't replace a newer note. */
  private latest = 0;

  constructor(private readonly deps: LeagueNotesDeps) {}

  /** A read of the league ended as `kind` (null: nothing to say). */
  async reported(leagueId: string, season: number, kind: NoteKind | null): Promise<void> {
    if (kind === null) return;
    const mine = (this.latest += 1);
    const handlers = {
      run: (action: NoteAction) => void this.run(action, leagueId, season),
      close: () => {
        if (kind !== "sent") this.closed.add(leagueId);
        this.deps.panel.setNote(null, handlers);
      },
    };
    if (kind === "sent") {
      const first = await this.deps
        .ask(this.request("first-time", leagueId, season))
        .then((answer) => answer?.first === true)
        .catch(() => false);
      if (mine !== this.latest) return;
      this.deps.panel.setNote(first ? noteView("sent") : null, handlers);
      return;
    }
    if (this.closed.has(leagueId)) return;
    this.deps.panel.setNote(noteView(kind), handlers);
  }

  private request(action: NoteRequest["action"], leagueId: string, season: number): NoteRequest {
    return { kind: NOTE_MESSAGE, action, leagueId, season };
  }

  private async run(action: NoteAction, leagueId: string, season: number): Promise<void> {
    try {
      await this.deps.ask(
        this.request(action === "settings" ? "open-settings" : "open-league", leagueId, season),
      );
    } catch {
      // The extension was reloaded under this page: nothing to open.
    }
  }
}

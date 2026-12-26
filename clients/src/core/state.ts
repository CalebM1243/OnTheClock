/**
 * What the client knows about one draft: the connection, the last board, and the
 * last predictions and advice for the person's team. A plain value and a pure
 * function that folds events into it, so every state the panel can be in can be
 * built in a test.
 */
import type {
  AvailabilityReport,
  DraftPick,
  DraftSnapshot,
  Presence,
  ServedAdvice,
  ServedReport,
  TeamPresence,
} from "./api.gen";
import { blockFromServer, type BlockNews } from "./auction-block";
import type { ChannelStatus } from "./channel";
import type { ChannelMessage, LiveMessage, NewsFlag } from "./messages";

export interface DraftState {
  readonly connection: ChannelStatus;
  /** When (the page's clock, ms) `connection` last changed; null when the event
   * carried no time. The countdown to the next try is counted from here. */
  readonly statusAt: number | null;
  /** When the current trouble began (the first status that was not "all well"), null
   * while all is well or when no time came with the events. */
  readonly troubleSince: number | null;
  readonly live: LiveMessage | null;
  readonly report: AvailabilityReport | null;
  /** Why there are no predictions, when the server said so. */
  readonly noReport: string | null;
  readonly advice: ServedAdvice | null;
  /** Why there is no advice, when the server said so. */
  readonly noAdvice: string | null;
  /** Once the draft is over: every team graded and the league power-ranked. */
  readonly draftReport: ServedReport | null;
  /** Why there is no draft report, when the server said so. */
  readonly noDraftReport: string | null;
  /** What the person has said about who makes each team's picks, by slot, as the
   * server last answered (teams it does not list are left to the model); null until
   * the person has said anything in this draft. */
  readonly said: Readonly<Record<number, Presence>> | null;
  /** The board version shown when the server's last answer came. A report worked out
   * for a later board was worked out after that answer, so from then on the reports
   * say who picks (they also carry what was said from another screen). */
  readonly saidAt: number | null;
  /** The team whose word is on its way to the server. Only one word is on its way at
   * a time, so answers cannot come back out of order. */
  readonly saying: number | null;
  /** Why the last word did not reach the server. */
  readonly sayProblem: string | null;
  /** In a Sleeper auction, the player up for bids as the draft page (in the
   * extension) or the server last told it; null until one has said. */
  readonly block: BlockNews | null;
  /** How far this computer's clock runs ahead of Sleeper's (ms), one figure for each
   * of the last few words on the block: when it arrived less Sleeper's time for the
   * action (the page's socket), or less the server's clock as it sent it (the server
   * keeps close to Sleeper's). Each figure also counts the trip, so the smallest is
   * the best. */
  readonly sleeperLag: readonly number[];
  /** What the server's live news checks found, by player id (empty on a server
   * without them). About the players, not the team: it stays when the team changes. */
  readonly news: Readonly<Record<string, NewsFlag>>;
  /** The pick now on the clock and when (this clock) the page first heard of it, for
   * how long the person has waited for an answer; null between picks, or when the
   * time was not given. */
  readonly turnSince: { readonly pickNo: number; readonly at: number } | null;
  /** When (this clock) each pick made since the first board was first heard, by pick
   * number: how long ago the person's own pick landed. */
  readonly pickHeard: Readonly<Record<number, number>>;
  /** The last pick, not the person's, that took the player who was first on the
   * between-turns list; the view decides how long it is still worth saying. */
  readonly gone: GoneFromList | null;
}

export interface GoneFromList {
  /** The team whose list it was. */
  readonly managerId: string;
  readonly pickNo: number;
  readonly playerId: string;
  readonly name: string;
}

/** Socket news kept for the clock: enough that one late or stale frame doesn't
 * decide it, few enough that a clock set right mid-draft soon shows. */
export const SLEEPER_LAG_SAMPLES = 5;

export const EMPTY_STATE: DraftState = {
  connection: { phase: "idle" },
  statusAt: null,
  troubleSince: null,
  live: null,
  report: null,
  noReport: null,
  advice: null,
  noAdvice: null,
  draftReport: null,
  noDraftReport: null,
  said: null,
  saidAt: null,
  saying: null,
  sayProblem: null,
  block: null,
  sleeperLag: [],
  news: {},
  turnSince: null,
  pickHeard: {},
  gone: null,
};

export type StateEvent =
  /** `at`: this clock as the status arrived; without it the panel cannot count down
   * or say how long ago the connection was lost. */
  | { readonly kind: "status"; readonly status: ChannelStatus; readonly at?: number }
  /** `heardAt`: this clock as it arrived (for how far apart this clock and the
   * server's are, see `sleeperLag`). */
  | { readonly kind: "message"; readonly message: ChannelMessage; readonly heardAt?: number }
  /** Forget the draft (another draft). */
  | { readonly kind: "reset" }
  /** Forget the predictions and advice (another team): what the draft page said
   * about the draft stays. */
  | { readonly kind: "otherTeam" }
  /** The person's word on the team in `slot` is on its way. */
  | { readonly kind: "saying"; readonly slot: number }
  /** The server took it: `teams` is everything said about this draft's teams. */
  | { readonly kind: "said"; readonly teams: readonly TeamPresence[] }
  | { readonly kind: "sayFailed"; readonly detail: string }
  /** What the draft page says about the auction's block; `heardAt` (this clock)
   * when the page's socket just told it, for how far apart the two clocks are. */
  | { readonly kind: "block"; readonly news: BlockNews; readonly heardAt?: number };

export function reduce(state: DraftState, event: StateEvent): DraftState {
  switch (event.kind) {
    case "reset":
      return EMPTY_STATE;
    case "otherTeam":
      // The draft report is the same for every team: it stays.
      return {
        ...EMPTY_STATE,
        block: state.block,
        sleeperLag: state.sleeperLag,
        draftReport: state.draftReport,
        news: state.news,
      };
    case "status":
      return statusHeard(state, event.status, event.at ?? null);
    case "message":
      return applyMessage(state, event.message, event.heardAt);
    case "saying":
      // One word at a time: the panel holds every toggle while one is on its way.
      if (state.saying !== null) return state;
      return { ...state, saying: event.slot, sayProblem: null };
    case "said":
      // No word on its way: an answer to one the page has since forgotten.
      if (state.saying === null) return state;
      return {
        ...state,
        said: Object.fromEntries(event.teams.map((team) => [team.slot, team.presence])),
        saidAt: state.live?.snapshot.version ?? null,
        saying: null,
        sayProblem: null,
      };
    case "sayFailed":
      return { ...state, saying: null, sayProblem: event.detail };
    case "block":
      return blockHeard(state, event.news, event.heardAt);
  }
}

/** Whether a status is the connection being in trouble (as opposed to all well, a
 * first connect, or an end that is no trouble). */
export function inTrouble(status: ChannelStatus): boolean {
  switch (status.phase) {
    case "waiting":
      return true;
    case "connecting":
      return status.attempt > 1;
    case "stopped":
      return status.reason !== "finished" && status.reason !== "stopped";
    default:
      return false;
  }
}

/** When the trouble began after `status`: trouble ends only with the channel open
 * again or an end that is no trouble (the draft over, stopped on purpose). A try that
 * is running (even "attempt 1", which a channel that had held for a while counts from
 * zero, or after "Try now") is part of the trouble that is on. */
function troubleAfter(
  before: number | null,
  status: ChannelStatus,
  at: number | null,
): number | null {
  if (status.phase === "open" || status.phase === "idle") return null;
  if (status.phase === "stopped" && !inTrouble(status)) return null;
  if (before !== null) return before;
  return inTrouble(status) ? at : null;
}

function statusHeard(state: DraftState, status: ChannelStatus, at: number | null): DraftState {
  const troubleSince = troubleAfter(state.troubleSince, status, at);
  return { ...state, connection: status, statusAt: at, troubleSince };
}

/** The server's whole-draft check is running for this answer. An older server's advice
 * has no such field, though the generated type says it does, and then there is nothing
 * to wait for. */
export function planIsPending(served: ServedAdvice): boolean {
  return (served as { planPending?: boolean }).planPending === true;
}

/** Take a word on the block. `heardAt` (this clock) and `sentAt` (Sleeper's, or the
 * server's) are two readings of about the same moment, for `sleeperLag`. */
function blockHeard(
  state: DraftState,
  news: BlockNews,
  heardAt: number | undefined,
  sentAt: number = news.at,
): DraftState {
  const sleeperLag = lagHeard(state.sleeperLag, sentAt, heardAt);
  // The page's socket and Sleeper's API both tell it; an older copy arriving late
  // must not bring back a player who has since sold.
  if (state.block !== null && news.at < state.block.at) {
    return sleeperLag === state.sleeperLag ? state : { ...state, sleeperLag };
  }
  return { ...state, block: news, sleeperLag };
}

function lagHeard(
  lag: readonly number[],
  sentAt: number,
  heardAt: number | undefined,
): readonly number[] {
  if (heardAt === undefined || !(sentAt > 0)) return lag;
  return [...lag, heardAt - sentAt].slice(-SLEEPER_LAG_SAMPLES);
}

/** How far this computer's clock runs ahead of Sleeper's (ms; less than 0 behind):
 * 0 until the page's socket has told something. Sleeper's times (when bidding ends)
 * are compared with this clock less it. */
export function aheadOfSleeper(state: DraftState): number {
  return state.sleeperLag.length === 0 ? 0 : Math.min(...state.sleeperLag);
}

/** Every id a pick can be known by in an option list (see `takenPlayers`). */
export function pickIds(pick: DraftPick): string[] {
  const key = pick.player.playerKey;
  return key.startsWith("sleeper:") ? [key, key.slice("sleeper:".length)] : [key];
}

/** The player who was first on the between-turns list is taken by a new pick that is
 * not the person's: remembered, the latest such player only. The list is the one the
 * panel shows, so players already taken on the board before are not on it. */
function goneAfter(
  state: DraftState,
  before: DraftSnapshot | undefined,
  after: DraftSnapshot,
): GoneFromList | null {
  const draft = state.advice?.advice;
  if (before === undefined || draft === undefined || draft.onTheClock) return state.gone;
  const known = new Set(before.picks.map((pick) => pick.pickNo));
  const fresh = after.picks.filter((pick) => !known.has(pick.pickNo));
  if (fresh.length === 0) return state.gone;
  const taken = new Set(before.picks.flatMap(pickIds));
  let list = draft.advice.options.filter((option) => !taken.has(option.playerId));
  let gone = state.gone;
  for (const pick of [...fresh].sort((a, b) => a.pickNo - b.pickNo)) {
    const ids = pickIds(pick);
    const first = list[0];
    if (
      first !== undefined &&
      ids.includes(first.playerId) &&
      pick.manager.platformId !== draft.managerId
    ) {
      gone = {
        managerId: draft.managerId,
        pickNo: pick.pickNo,
        playerId: first.playerId,
        name: first.name,
      };
    }
    list = list.filter((option) => !ids.includes(option.playerId));
  }
  return gone;
}

/** A board says when the server sent it: with when it was heard, that is how far this
 * device's clock runs from the true time (as for an auction's block). */
function clockHeard(
  state: DraftState,
  message: LiveMessage,
  heardAt: number | undefined,
): DraftState {
  const sentAt = message.sentAt === undefined ? Number.NaN : Date.parse(message.sentAt);
  const sleeperLag = lagHeard(state.sleeperLag, sentAt, heardAt);
  return sleeperLag === state.sleeperLag ? state : { ...state, sleeperLag };
}

/** The time the pick on the clock was first heard: kept while boards for the same pick
 * come. */
function turnAfter(
  before: DraftState["turnSince"],
  board: DraftSnapshot,
  heardAt: number | undefined,
): DraftState["turnSince"] {
  const pickNo = board.onTheClock?.pickNo;
  if (pickNo === undefined) return null;
  if (before?.pickNo === pickNo) return before;
  return heardAt === undefined ? null : { pickNo, at: heardAt };
}

/** Picks that are new on this board get the time they were heard; a pick undone and made
 * again is new again. The first board's picks were made before anyone was looking. */
function heardPicks(
  heard: DraftState["pickHeard"],
  before: DraftSnapshot | undefined,
  after: DraftSnapshot,
  heardAt: number | undefined,
): DraftState["pickHeard"] {
  if (before === undefined || heardAt === undefined) return heard;
  const known = new Set(before.picks.map((pick) => pick.pickNo));
  const fresh = after.picks.filter((pick) => !known.has(pick.pickNo));
  if (fresh.length === 0) return heard;
  return { ...heard, ...Object.fromEntries(fresh.map((pick) => [pick.pickNo, heardAt])) };
}

/** The board with the draft's nightly pause on it, where the clock is worked out. */
function withNightPause(message: LiveMessage): LiveMessage {
  const startMinute = message.pauseStartMinute ?? null;
  const endMinute = message.pauseEndMinute ?? null;
  if (startMinute === null || endMinute === null) return message;
  const pause = { startMinute, endMinute };
  return { ...message, snapshot: { ...message.snapshot, pause } as LiveMessage["snapshot"] };
}

function liveHeard(
  state: DraftState,
  message: LiveMessage,
  heardAt: number | undefined,
): DraftState {
  message = withNightPause(message);
  const before = state.live?.snapshot;
  const after = message.snapshot;
  // When the server starts a new feed for the draft its versions start again
  // from zero. Reports for the old feed's versions would then look newer than
  // the board, so they go. So does what the person said about the teams: the
  // server that restarted no longer knows it (it keeps it in memory), and kept
  // here, against a board version from the old feed, it showed the person's
  // word over the new feed's reports for most of the rest of the draft while
  // the predictions ignored it.
  const restarted =
    before !== undefined &&
    (before.context.draftId !== after.context.draftId || after.version < before.version);
  if (restarted) {
    const otherDraft = before?.context.draftId !== after.context.draftId;
    const news = otherDraft ? {} : state.news;
    return {
      ...state,
      live: message,
      report: null,
      advice: null,
      news,
      said: null,
      saidAt: null,
      turnSince: turnAfter(null, after, heardAt),
      pickHeard: {},
      gone: null,
    };
  }
  return {
    ...state,
    live: message,
    turnSince: turnAfter(state.turnSince, after, heardAt),
    pickHeard: heardPicks(state.pickHeard, before, after, heardAt),
    gone: goneAfter(state, before, after),
  };
}

function applyMessage(
  state: DraftState,
  message: ChannelMessage,
  heardAt: number | undefined,
): DraftState {
  switch (message.type) {
    case "live":
      return clockHeard(liveHeard(state, message, heardAt), message, heardAt);
    case "availability": {
      const report = { ...state, report: message.report, noReport: null };
      const later = state.saidAt === null || message.report.engineVersion > state.saidAt;
      return later ? { ...report, said: null, saidAt: null } : report;
    }
    case "unavailable":
      return { ...state, report: null, noReport: message.detail };
    case "advice": {
      const { type: _type, ...advice } = message;
      return { ...state, advice, noAdvice: null };
    }
    case "adviceUnavailable":
    case "busy": // no place for advice yet: the board stands, and says why
      return { ...state, advice: null, noAdvice: message.detail };
    case "report": {
      const { type: _type, ...served } = message;
      return { ...state, draftReport: served, noDraftReport: null };
    }
    case "reportUnavailable":
      // A report already in hand (a later connection could not work one out) stays.
      return state.draftReport !== null ? state : { ...state, noDraftReport: message.detail };
    case "block":
      return blockHeard(state, blockFromServer(message), heardAt, Date.parse(message.sentAt));
    case "moved":
      return state; // the page that opened the channel follows the new id
    case "news":
      return {
        ...state,
        news: Object.fromEntries(message.flags.map((flag) => [flag.playerId, flag])),
      };
  }
}

/** A small store around `reduce` for the UI to subscribe to. */
export class DraftStore {
  private current: DraftState = EMPTY_STATE;
  private readonly listeners = new Set<(state: DraftState) => void>();

  get state(): DraftState {
    return this.current;
  }

  dispatch(event: StateEvent): void {
    const next = reduce(this.current, event);
    if (next === this.current) return;
    this.current = next;
    // A copy: a listener may unsubscribe while it is being told.
    for (const listener of [...this.listeners]) listener(next);
  }

  subscribe(listener: (state: DraftState) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}

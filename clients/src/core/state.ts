/**
 * What the client knows about one draft: the connection, the last board, and the
 * last predictions and advice for the person's team. A plain value and a pure
 * function that folds events into it, so every state the panel can be in can be
 * built in a test.
 */
import type { AvailabilityReport, Presence, ServedAdvice, TeamPresence } from "./api.gen";
import type { ChannelStatus } from "./channel";
import type { ChannelMessage, LiveMessage } from "./messages";

export interface DraftState {
  readonly connection: ChannelStatus;
  readonly live: LiveMessage | null;
  readonly report: AvailabilityReport | null;
  /** Why there are no predictions, when the server said so. */
  readonly noReport: string | null;
  readonly advice: ServedAdvice | null;
  /** Why there is no advice, when the server said so. */
  readonly noAdvice: string | null;
  /** What the person has said about who makes each team's picks, by slot, as the
   * server last answered (teams it does not list are left to the model); null until
   * the person has said anything in this draft. */
  readonly said: Readonly<Record<number, Presence>> | null;
  /** The team whose word is on its way to the server. */
  readonly saying: number | null;
  /** Why the last word did not reach the server. */
  readonly sayProblem: string | null;
}

export const EMPTY_STATE: DraftState = {
  connection: { phase: "idle" },
  live: null,
  report: null,
  noReport: null,
  advice: null,
  noAdvice: null,
  said: null,
  saying: null,
  sayProblem: null,
};

export type StateEvent =
  | { readonly kind: "status"; readonly status: ChannelStatus }
  | { readonly kind: "message"; readonly message: ChannelMessage }
  /** Forget the draft (another draft, another team). */
  | { readonly kind: "reset" }
  /** The person's word on the team in `slot` is on its way. */
  | { readonly kind: "saying"; readonly slot: number }
  /** The server took it: `teams` is everything said about this draft's teams. */
  | { readonly kind: "said"; readonly teams: readonly TeamPresence[] }
  | { readonly kind: "sayFailed"; readonly detail: string };

export function reduce(state: DraftState, event: StateEvent): DraftState {
  switch (event.kind) {
    case "reset":
      return EMPTY_STATE;
    case "status":
      return { ...state, connection: event.status };
    case "message":
      return applyMessage(state, event.message);
    case "saying":
      return { ...state, saying: event.slot, sayProblem: null };
    case "said":
      return {
        ...state,
        said: Object.fromEntries(event.teams.map((team) => [team.slot, team.presence])),
        saying: null,
        sayProblem: null,
      };
    case "sayFailed":
      return { ...state, saying: null, sayProblem: event.detail };
  }
}

function applyMessage(state: DraftState, message: ChannelMessage): DraftState {
  switch (message.type) {
    case "live": {
      const before = state.live?.snapshot;
      const after = message.snapshot;
      // When the server starts a new feed for the draft its versions start again
      // from zero. Reports for the old feed's versions would then look newer than
      // the board, so they go.
      const restarted =
        before !== undefined &&
        (before.context.draftId !== after.context.draftId || after.version < before.version);
      if (restarted) return { ...state, live: message, report: null, advice: null };
      return { ...state, live: message };
    }
    case "availability":
      return { ...state, report: message.report, noReport: null };
    case "unavailable":
      return { ...state, report: null, noReport: message.detail };
    case "advice": {
      const { type: _type, ...advice } = message;
      return { ...state, advice, noAdvice: null };
    }
    case "adviceUnavailable":
      return { ...state, advice: null, noAdvice: message.detail };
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

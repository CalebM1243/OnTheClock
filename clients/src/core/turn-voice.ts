/**
 * What the voice says about the person's turn, and when: two picks away, on the clock
 * (with the best pick, once the advice has settled), and ten seconds left. Three
 * sentences, no more. It follows the signals of `turn-signal.ts`, so each is said once
 * a turn and never for a turn that had begun when the page was opened.
 */
import type { TurnSignal } from "./turn-signal";
import type { PanelView } from "./view";

export const POSITION_WORDS: Readonly<Record<string, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "wide receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

/** The longest the sentence on the clock waits for the advice to settle. */
export const NAME_WAIT_MS = 4000;

/** The most players a toss-up names aloud. */
const TOSS_UP_SPOKEN = 3;

const TEN_LEFT = "Ten seconds left.";

/** Words to say, "hush" to cut off what is being said, or nothing new. */
export type Utterance = { readonly say: string } | "hush" | null;

/** "Best pick: Al Back, running back.", or a toss-up's names; empty with no fresh advice. */
function bestWords(view: PanelView): string {
  const { advice } = view;
  const best = advice.fresh && !advice.defendersLead ? advice.best : null;
  if (best === null) return "";
  if (best.tossUp === null) {
    const position = best.position === null ? undefined : POSITION_WORDS[best.position];
    return ` Best pick: ${[best.name, position].filter(Boolean).join(", ")}.`;
  }
  const level = best.level.flatMap((id) => advice.listed.find((row) => row.playerId === id) ?? []);
  const names = [best, ...level].slice(0, TOSS_UP_SPOKEN).map((player) => player.name);
  const last = names.pop() as string;
  return ` Toss-up: ${names.length === 0 ? last : `${names.join(", ")} and ${last}`}.`;
}

function turnWords(view: PanelView): string {
  if (view.clock?.headline === "Your turn to nominate") return "Your turn to nominate.";
  return `You're on the clock.${bestWords(view)}`;
}

const settled = (view: PanelView): boolean =>
  view.advice.fresh && view.advice.pending === null && view.advice.best !== null;

export class TurnVoice {
  /** The turn whose sentence is still waiting for its name, and since when. */
  private waiting: { readonly turn: string; readonly since: number } | null = null;
  /** The turn last spoken of, until its words are cut off. */
  private spoken: string | null = null;
  /** "You're up" has been said for the turn now coming. */
  private warned = false;

  observe(view: PanelView, signal: TurnSignal | null, now: number): Utterance {
    const clock = view.clock;
    // A lost line says nothing new: the board may have moved on.
    if (clock === null || view.connection.tone !== "live" || view.boardBehind) return this.cut();
    if (clock.mode !== "mine" || clock.turn === undefined || view.advice.landed !== null) {
      this.waiting = null;
      return this.coming(view) ?? this.cut();
    }
    this.warned = false;
    const turn = clock.turn;
    if (signal === "start") this.waiting = { turn, since: now };
    if (this.waiting !== null && this.waiting.turn !== turn) this.waiting = null;
    if (this.waiting !== null) return this.onClock(view, signal, now);
    if (signal === "low") return this.say(turn, TEN_LEFT);
    return this.spoken === turn ? null : this.cut();
  }

  /** The sentence on the clock, once the advice has settled or it has waited enough. */
  private onClock(view: PanelView, signal: TurnSignal | null, now: number): Utterance {
    const { turn, since } = this.waiting as { turn: string; since: number };
    const due = now - since >= NAME_WAIT_MS || signal === "low";
    if (!due && !settled(view)) return this.spoken === turn ? null : this.cut();
    this.waiting = null;
    return this.say(turn, signal === "low" ? `${turnWords(view)} ${TEN_LEFT}` : turnWords(view));
  }

  /** "You're up in two picks", once for each turn that comes. */
  private coming(view: PanelView): Utterance {
    const before = view.clock?.mode === "waiting" ? view.clock.picksBefore : undefined;
    if (before === undefined || before < 1) return null;
    if (before > 2) {
      this.warned = false;
      return null;
    }
    if (this.warned) return null;
    this.warned = true;
    this.spoken = null;
    return { say: `You're up in ${before === 1 ? "one pick" : "two picks"}.` };
  }

  private say(turn: string, words: string): Utterance {
    this.spoken = turn;
    return { say: words };
  }

  private cut(): Utterance {
    if (this.spoken === null) return null;
    this.spoken = null;
    return "hush";
  }
}

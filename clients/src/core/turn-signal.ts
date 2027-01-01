/**
 * "You're up", said where a person who is looking elsewhere notices: the tab title, and
 * (only if they ask) a buzz and a sound.
 *
 * Everything here works from the panel's view, which changes as the server's messages
 * arrive, so a hidden tab (whose timers are slowed) still hears of its turn at once.
 */
import { clockText } from "./format";
import type { PanelView } from "./view";

export type TurnSignal = "start" | "low";

/** Seconds left at which a second signal is given. */
export const LOW_SECONDS = 10;

/** The title's time moves in steps of this many seconds, so the tab does not flicker. */
const TITLE_STEP = 5;

/** The view can be believed: the connection is up and the board is not behind. */
function current(view: PanelView): boolean {
  return view.connection.tone === "live" && !view.boardBehind;
}

/** The tab's title for this view; `idle` is the page's own title. With a league's name
 * (the website's live draft) the title ends with it, so two drafts open at once can be
 * told apart, and between turns it is the name. */
export function turnTitle(view: PanelView, idle: string, league: string | null = null): string {
  const between = league === null ? idle : `${league} - Handcuff`;
  const end = league ?? "Handcuff";
  const clock = view.clock;
  if (clock === null || !current(view)) return between;
  if (clock.mode === "mine") {
    if (clock.headline === "Your turn to nominate") return `${clock.headline} - ${end}`;
    const left = clock.secondsLeft === null ? 0 : clock.secondsLeft;
    const shown = Math.floor(left / TITLE_STEP) * TITLE_STEP;
    return shown > 0 ? `Your pick! ${clockText(shown)} - ${end}` : `Your pick! - ${end}`;
  }
  const before = clock.picksBefore;
  if (clock.mode !== "waiting" || before === undefined || before < 1 || before > 3) return between;
  return `${before} ${before === 1 ? "pick" : "picks"} away - ${end}`;
}

/** A league's name as a heading or title shows it: a stranger's text, so control
 * characters go and nothing else; null when nothing is left. */
export function shownLeagueName(name: string | null | undefined): string | null {
  const clean = (name ?? "").replace(/\p{Cc}+/gu, " ").trim();
  return clean === "" ? null : clean;
}

/** Says when to signal: once when the person's turn starts and once at 10 seconds left,
 * never for a turn that had begun when the page was opened, and never twice for one
 * turn (a reconnect repeats the same board). */
export class TurnSignaler {
  private opened = false;
  /** Turns already under way when first seen: no signals for them. */
  private readonly past = new Set<string>();
  private readonly started = new Set<string>();
  private readonly low = new Set<string>();

  observe(view: PanelView): TurnSignal | null {
    const clock = view.clock;
    if (clock === null || !current(view)) return null;
    // With no team chosen yet, nothing says whose turn it is.
    if (clock.mode === "waiting" && clock.picksBefore === undefined) return null;
    const first = !this.opened;
    this.opened = true;
    if (clock.mode !== "mine" || clock.turn === undefined) return null;
    const turn = clock.turn;
    if (first) this.past.add(turn);
    if (this.past.has(turn)) return null;
    if (!this.started.has(turn)) {
      this.started.add(turn);
      // A turn found with its last seconds running is signaled once, not twice.
      if (clock.secondsLeft !== null && clock.secondsLeft <= LOW_SECONDS) this.low.add(turn);
      return "start";
    }
    if (this.low.has(turn)) return null;
    if (clock.secondsLeft === null || clock.secondsLeft > LOW_SECONDS) return null;
    this.low.add(turn);
    return "low";
  }
}

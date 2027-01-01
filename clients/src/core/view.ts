/**
 * Turns what the server sent into what the panel shows: the words, the numbers and
 * which of its states it is in. Pure functions of the state, the person's team and
 * the time, so every screen can be built and checked in a test without a browser.
 *
 * Team and player names come from other people (a team can be called anything).
 * They pass through here as plain strings and are only ever rendered as text.
 */
import { IDP_PANEL_NOTE, defenderNeeds, defenderSpotsIn } from "./idp";
import { allPicksIn, ownDraftEnd, shortWords, teamLine } from "./your-team";
import type {
  AuctionAdvice,
  AuctionOption,
  AvailabilityReport,
  DraftPick,
  DraftSnapshot,
  DynastyView,
  ExpertRanksUsed,
  Manager,
  OpponentOutlook,
  Option,
  OptionFinding,
  Position,
  Presence,
  ServedAdvice,
  TeamState,
  UpcomingPick,
  PositionWait,
} from "./api.gen";
import { steadied, waitWords } from "./wait-time";
import type { AuctionBlock, BlockNews } from "./auction-block";
import { latestSale, moneyWords, soldView, teamMoney } from "./auction-floor";
import type { SoldView, TeamMoney } from "./auction-floor";
import type { ChannelStatus, StopReason } from "./channel";
import {
  criterionName,
  managerName,
  ordinal,
  percent,
  pickLabel,
  points,
  signedPoints,
  safeLink,
  slotName,
  slotsByManager,
} from "./format";
import type { GoneHit } from "./finder";
import {
  limitNotes,
  openNow,
  openStarterFor,
  teamSheet,
  teamSize,
  type TeamSheet,
} from "./my-team";
import { type NightPause, pausedMs, pausedUntil } from "./night-pause";
import { injuryLookup, type InjuryLookup, type InjuryView } from "./injury";
import type { LiveMessage, NewsFlag } from "./messages";
import { reportView, type ReportView } from "./report-view";
import { aheadOfSleeper, pickIds, planIsPending, type DraftState } from "./state";
import { unappliedNote } from "./unapplied";
import { rookieDraft } from "./rookie";
import { EARLY_HEADINGS, WAIT_HEADINGS, earlyPick, saysEarly, type EarlyPick } from "./early-pick";
import { bareId } from "./player-id";
import { clubName } from "./short-name";
import { withNextPicks, type NextView } from "./next-picks";

export type Tone = "live" | "busy" | "problem" | "ended";

export interface ConnectionView {
  readonly tone: Tone;
  readonly label: string;
  /** A sentence for the person when something is wrong, else null. */
  readonly detail: string | null;
  /** True when a "Try again" button makes sense. */
  readonly canRetry: boolean;
  /** True when the settings (server address, token) need the person's attention. */
  readonly needsSettings: boolean;
  /** The draft can't be found: a page with a link box offers it before trying again. */
  readonly chooseAnother?: true;
  /** Whole seconds since the trouble began, when the clock was given (else absent). */
  readonly lostFor?: number;
  /** With a board on the panel and the clock known: the part of `detail` that stays
   * the same while the connection is down (said to a screen reader as an alert), and
   * the counting part ("Lost 9 s ago. Trying again in 3 s."), which changes every
   * second and must not be read out each time. */
  readonly alert?: string;
  readonly counting?: string;
  /** The retry button's words when it is not "Try again": a wait that is running is
   * cut short with "Try now". */
  readonly retryLabel?: string;
  /** The settings button's words when it is not "Open settings" (also shown over a
   * board that is still on screen). */
  readonly settingsLabel?: string;
}

/** An ESPN draft the phone has lost after a server restart: still looking for it
 * again, or no longer looking. */
export type Refind = "searching" | "lost";

/** The connection while the page looks for its ESPN draft again (the extension
 * starts a new feed after a restart), and once it has stopped looking. */
export function refindView(refind: Refind): ConnectionView {
  const plain = { canRetry: false };
  return refind === "searching"
    ? {
        ...plain,
        tone: "busy",
        label: "Finding your draft again…",
        detail:
          "We restarted and are looking for your ESPN draft again. This is the last board we saw.",
        needsSettings: false,
      }
    : {
        ...plain,
        tone: "problem",
        label: "ESPN draft not found",
        detail:
          "Handcuff can't find your ESPN draft. Check that the ESPN draft room is open on your computer with the extension on, then choose the draft from the list.",
        needsSettings: true,
        settingsLabel: "Open the draft list",
      };
}

/** From this long into the trouble a board's notice offers "Copy diagnostics": a
 * blip that mends itself needs no bug report, and the button took half the line. */
export const DIAGNOSTICS_AFTER_SECONDS = 30;

export interface TeamChoice {
  readonly slot: number;
  readonly name: string;
}

export type ClockMode =
  "mine" | "waiting" | "preDraft" | "paused" | "complete" | "noPicksLeft" | "noOrder";

export interface ClockView {
  readonly mode: ClockMode;
  readonly headline: string;
  readonly sub: string;
  /** Estimated seconds left for the pick on the clock; null when unknown. */
  readonly secondsLeft: number | null;
  /** Before the draft: seconds until it is due to start, when that is within a day. */
  readonly startSeconds?: number;
  /** Picks made before the person's next one, while others pick. */
  readonly picksBefore?: number;
  /** Names the person's turn now under way (`mine`): the pick they are up for. */
  readonly turn?: string;
  /** In an auction: the person's money and the spots it still has to fill. */
  readonly money?: { readonly left: number; readonly spots: number };
  /** In an auction: the latest player sold is the person's, until the next sale. */
  readonly won?: boolean;
}

/** The most the person was ready to pay for the player sold last, where the page knows it
 * (practice). Matched by name: the page may hear of a sale before the board does. */
export interface LastBid {
  readonly name: string;
  readonly most: number;
}

/** One research finding behind a player's numbers, in words. The summary is text
 * the research wrote: shown as text, never as markup. */
export interface FindingView {
  readonly criterion: string;
  /** "+4% points", "-6% points", "about 15.5 of 17 games", or null when it only
   * changes how sure the numbers are. */
  readonly effect: string | null;
  readonly summary: string;
  /** "fairly sure" and the like, from the finding's confidence. */
  readonly confidence: string;
  readonly links: readonly { readonly href: string; readonly host: string }[];
}

/** Fresh news a live check found about a player (between picks), in words. Shown
 * on him; it does not move his numbers. Text, never markup. */
export interface NewsView {
  /** "Injury", "Depth chart", ... */
  readonly label: string;
  readonly major: boolean;
  readonly summary: string;
  readonly links: readonly { readonly href: string; readonly host: string }[];
}

export interface OptionRow {
  /** His injury status, if it gets a tag (see `injury.ts`). */
  readonly injury: InjuryView | null;
  readonly rank: number;
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  /** How far behind the best option, in points of team value; null when the two
   * can't be compared. */
  readonly behind: number | null;
  /** The chance in the list's odds column (see `AdviceView.oddsLabel`). */
  readonly chance: number | null;
  readonly role: string;
  readonly findings: readonly FindingView[];
  /** News found on him between picks, if any. */
  readonly news: NewsView | null;
  /** In a dynasty draft: "Age 24 · next 4 seasons 210, 196, 180, 166"; else null. */
  readonly dynastyLine: string | null;
}

export interface BestPick {
  /** His injury status, if it gets a tag (see `injury.ts`). */
  readonly injury: InjuryView | null;
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  readonly projectedPoints: number;
  readonly teamValue: number;
  readonly role: string;
  /** What the band under the name says beside the role; null: the role alone. */
  readonly band: LeadBand | null;
  /** The other players within a toss-up of this one, by id. */
  readonly level: readonly string[];
  readonly reasons: readonly string[];
  readonly findings: readonly FindingView[];
  readonly news: NewsView | null;
  readonly dynastyLine: string | null;
  /** On the clock with fresh advice, when the second option is within the toss-up line
   * (`tossUpLine`: 1 point for a quick answer, 3 for a whole-draft one): "Toss-up with
   * Saquon Barkley (0.9 points)", or "Toss-up with A and B" for a whole-draft answer; else null. */
  readonly tossUp: string | null;
  /** On a kicker, defense or second quarterback suggested early, "Why a kicker now" (or
   * "The kicker can wait", when he is likely to last and another is as good a pick):
   * stands over the reasons, which then all show at once. Else null or left out. */
  readonly early?: string | null;
}

/** The band of the best-pick card. In a draft the whole-draft check orders, how far ahead
 * of the next player he is, or that it is a toss-up; in any other, what he adds. */
export interface LeadBand {
  readonly kind: "lead" | "toss" | "value";
  readonly big: string;
  readonly words: string;
  /** A second, smaller line under `words`. */
  readonly small: string | null;
}

/** What kind of dynasty draft this is, and how far to trust its multi-season numbers. */
export interface DynastyBanner {
  /** "Dynasty startup", "Rookie draft · rookies only"... */
  readonly title: string;
  readonly calibrated: boolean;
  /** Said plainly while the numbers are not calibrated; null once they are. */
  readonly note: string | null;
}

/** One player in an auction: in dollars. */
export interface AuctionRow {
  readonly injury: InjuryView | null;
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  /** What he is worth to the person's team. */
  readonly worth: number;
  /** What the other teams are likely to pay for him. */
  readonly price: number;
  /** The most to bid: his worth, no more than the team can bid. */
  readonly bidUpTo: number;
  /** What the room pays him 80% of the time ("$9–24"), when the server gave a range. */
  readonly priceRange: string | null;
  /** He is worth more to the team than he is likely to go for. */
  readonly bargain: boolean;
  /** In a dynasty auction: his age and next seasons (see `OptionRow.dynastyLine`). */
  readonly dynastyLine: string | null;
}

export interface AuctionView {
  /** The most the team can bid on one player and still fill every spot at $1. */
  readonly maxBid: number;
  /** The most any other team can bid. */
  readonly othersMaxBid: number | null;
  /** "This room pays about 25% over usual prices…" when its sales so far have run
   * well over or under the usual prices (the likely prices count it); else null. */
  readonly heat: string | null;
  /** A row the server found past the list, with the status and club the list's rows get. */
  /** For the rows found past the list: who carries a status tag. */
  readonly injured: ReadonlyMap<string, InjuryView>;
  /** Most worth to the team first. */
  readonly rows: readonly AuctionRow[];
  /** Players to put up: the room will pay more for them than they are worth here. */
  readonly nominate: readonly AuctionRow[];
  /** Only when `nominate` is empty (late, when the others are short of money nothing
   * drains them): the players worth most to the team, to put up and buy. The simulated
   * auctions' advice seat already nominates this way, and it scored no worse than the
   * drains (December 2026 nomination test); nominating the biggest bargains instead
   * cost about 2 points a season of projected strength (issue 350). */
  readonly putUp: readonly AuctionRow[];
  /** The player up for bids right now, when the draft page has told it. */
  readonly onBlock: OnBlockView | null;
  /** The latest sale: it has the block's place until somebody is put up. */
  readonly sold?: SoldView | null;
  /** It is the person's turn to put a player up: the suggestions to nominate go above
   * the list of players, where they can be seen. */
  readonly nominateFirst: boolean;
  /** Said where whom to put up is listed, when there is nobody to list. */
  readonly putUpWords: string | null;
}

/** What to do about the player up for bids: raise up to `bidUpTo`, hold (the person
 * has the high bid), or let him go. */
export type BlockVerdict = "bid" | "lead" | "letGo";

/** The player up for bids in an auction, and what he is worth to the person. */
export interface OnBlockView {
  /** What the card calls him when `name` is null. */
  readonly stranger: string;
  readonly injury: InjuryView | null;
  readonly playerId: string;
  /** Null when he isn't on the value sheet: the page shows his name. */
  readonly name: string | null;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  /** The high bid, in dollars. */
  readonly bid: number;
  /** The high bid and who holds it: "$3 by Team 2", "$3 by you". */
  readonly bidLine: string;
  /** The holder alone: "by Team 2", "by you"; "" when nobody is said to hold it. */
  readonly bidBy: string;
  /** Seconds until bidding ends, as Sleeper set it; null when unknown. */
  readonly secondsLeft: number | null;
  readonly verdict: BlockVerdict;
  /** "Bid up to $45", "Let go", "You lead at $3". */
  readonly headline: string;
  /** Why, in one line. */
  readonly detail: string;
  /** The most to bid on him; null when he isn't on the sheet. */
  readonly bidUpTo: number | null;
  /** What he will likely go for (it is in `detail`); null when he isn't on the sheet. */
  readonly likelyPrice: number | null;
}

/** The player the person has just drafted, shown where the grey shapes of the wait for
 * the next plan would be. */
export interface LandedView {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  /** "1.03" and "3rd overall". */
  readonly pick: string;
  readonly overall: string;
  /** "Your RB1", counted over the team's players in the order drafted; null when the
   * position is unknown. */
  readonly role: string | null;
  /** The pick the plan is for ("2.10"); null after the person's last pick. */
  readonly next: string | null;
  /** The sentence a screen reader hears, once. */
  readonly spoken: string;
}

export interface AdviceView {
  /** `ready`: there is advice. `pending`: expected, not here yet. `none`: there is
   * none for this draft, and `reason` says why. `noTeam`: no team chosen. */
  readonly status: "ready" | "pending" | "none" | "noTeam";
  readonly reason: string | null;
  /** False while the advice is for an earlier board than the one shown. */
  readonly fresh: boolean;
  readonly title: string;
  /** True while the connection is in trouble: the title says how old the advice is
   * and the card is drawn without the on-the-clock emphasis. */
  readonly connectionLost: boolean;
  readonly best: BestPick | null;
  /** Whom the person would probably get next, once the whole-draft check has said so. */
  readonly next?: NextView;
  readonly others: readonly OptionRow[];
  /** Every option as a row, in rank order, whichever of the card, the plan and `others`
   * show it: what the finder searches. Empty where there is no list of options. */
  readonly listed: readonly OptionRow[];
  /** Heading of the odds column, e.g. "There at 4.06"; null when there are no odds. */
  readonly oddsLabel: string | null;
  readonly notes: readonly string[];
  /** In an auction, the value sheet that stands in for the best pick and options. */
  readonly auction: AuctionView | null;
  /** In a dynasty draft (startup or rookie draft); null in any other. */
  readonly dynasty: DynastyBanner | null;
  /** Between turns in a snake or linear draft with odds: the short list to work down,
   * which stands in for the best-pick card, and what `others` then holds is the rest. */
  readonly plan: PlanView | null;
  /** On the clock, while the server's whole-draft check is still running: the first
   * player shown is today's answer and the check may replace him. */
  readonly checking: boolean;
  /** How sure the card on the person's turn is: `working` while the answer is for an
   * earlier board or is still being checked, `soFar` once that has taken too long to
   * keep waiting (it is then shown as the answer), null for a final one. */
  readonly pending: "working" | "soFar" | null;
  /** The pick the person is on the clock for ("pick-31"), else null. */
  readonly turn: string | null;
  /** The person's pick has just landed: its card stands in for the advice until the
   * plan for the next one is ready. Null otherwise. */
  readonly landed: LandedView | null;
  /** "Drake Maye is gone (Team 7, 6.04). He was first in your plan."; else null. */
  readonly gone: string | null;
  /** The name in `gone`, for the spoken line; null when `gone` is. */
  readonly goneName: string | null;
  /** In a league that starts defenders, once the picks left are no more than the open
   * starting spots: "Fill your defenders now: 7 spots open, 7 picks left"; else null. */
  readonly fillDefenders: string | null;
  /** Every open starting spot is a defender's: that card leads, and the players below
   * are only for someone who would rather take another. */
  readonly defendersLead?: true;
}

export interface PlanView {
  /** "First look": the list is the short calculation, the whole-draft check comes on
   * the person's turn. */
  readonly heading: string;
  /** In the advice's own order, with their true ranks. */
  readonly rows: readonly OptionRow[];
  /** The row (index) that is likely still there at the person's pick; null if none. */
  readonly likely: number | null;
  /** The table's name below it: "After them", "After him" after one row, or "All
   * options" after none. */
  readonly afterLabel: string;
  /** The row (index) that follows a gap in the ranks, so that "If those three are
   * gone…" is said above him; null when the rows run on from rank 1. */
  readonly apart: number | null;
  /** Under the rows: that the whole-draft check can put another first on the person's
   * turn; null in a draft that check is not run for. */
  readonly note: string | null;
  /** The names of those among the first three with next to no chance to be there, who
   * have no row. */
  readonly unlikely: readonly string[];
}

export interface OddsRow {
  /** His injury status, if it gets a tag (see `injury.ts`). */
  readonly injury: InjuryView | null;
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  /** His average pick; null when he isn't on the list this person may see. */
  readonly adp: number | null;
  readonly next: number;
  readonly following: number | null;
}

export interface OddsView {
  readonly status: "ready" | "pending" | "none" | "noTeam";
  readonly reason: string | null;
  readonly fresh: boolean;
  /** False when the person is on the clock: everyone left is there at this pick. */
  readonly showNext: boolean;
  /** What waiting costs at each position, when the advice for this turn carries it. */
  readonly waiting?: readonly PositionWait[];
  readonly nextLabel: string | null;
  readonly followingLabel: string | null;
  readonly rows: readonly OddsRow[];
  /** Whose average picks the rows show. */
  readonly picksFrom?: "sleeper" | "ffc";
  readonly notes: readonly string[];
}

export interface LikelyView {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  readonly chance: number;
}

/** One of the other teams' picks before the person's next turn. */
export interface UpcomingView {
  readonly pickNo: number;
  /** "3.08". */
  readonly pick: string;
  readonly team: string;
  /** The team's manager: the panel shows the pick on that team's card. */
  readonly managerId: string;
  readonly onTheClock: boolean;
  readonly likely: readonly LikelyView[];
}

export interface PositionCount {
  readonly position: string;
  readonly count: number;
}

export interface OpponentRow {
  readonly managerId: string;
  readonly name: string;
  readonly onTheClock: boolean;
  /** "3.08", or null when the team has no pick left. */
  readonly nextPick: string | null;
  /** True when the team picks before the person's next turn. */
  readonly beforeMe: boolean;
  /** "RB 2 · WR 1", or "No picks yet". */
  readonly roster: string;
  /** The same count by position: QB, RB, WR and TE always, in that order, and any other
   * once the team has one. Empty before its first pick. */
  readonly counts: readonly PositionCount[];
  /** Chance the team is on autopick; null when unknown. */
  readonly autopick: number | null;
  /** In an auction, "$54 left · bids up to $40"; null otherwise. */
  readonly budget: string | null;
  /** The same as numbers, with what the team can do about the player up for bids. */
  readonly money?: TeamMoney | null;
  /** The team's column, which the person's word on it is sent with. */
  readonly slot: number | null;
  /** Who the person says makes this team's picks ("auto": the model judges). */
  readonly presence: Presence;
  /** The person's word on this team is on its way to the server. */
  readonly saying: boolean;
  /** The likeliest picks of the team on the clock, when the server gave them and they
   * are not in `OpponentsView.upcoming` already. */
  readonly likely: readonly LikelyView[];
  /** What the manager's past drafts show ("Takes a QB early: 2 of 2 past drafts");
   * empty without history. */
  readonly habits: readonly string[];
}

export interface OpponentsView {
  readonly rows: readonly OpponentRow[];
  /** Every other team's pick before the person's next turn, in order, with who it
   * will likely take (empty without fresh predictions). On the person's turn: the
   * picks before the turn after it, see `onMyTurn`. */
  readonly upcoming: readonly UpcomingView[];
  /** Set on the person's turn when `upcoming` names the picks that follow it: after
   * this one turn, or after two in a row. */
  readonly onMyTurn?: "once" | "twice" | undefined;
  /** Why there are no likely picks, when there are none to show. */
  readonly note: string | null;
  /** True when the person can say who makes a team's picks: a draft with a pick
   * order that is not over. */
  readonly canSay: boolean;
  /** Why the last word did not reach the server. */
  readonly sayProblem: string | null;
  /** True until the draft runs. */
  readonly notStarted?: boolean;
}

export interface RosterLine {
  readonly name: string;
  readonly position: Position | null;
  readonly pick: string | null;
  readonly keeper: boolean;
}

export interface MyTeamView {
  /** The draft's season, which a list of byes must match. */
  readonly season: string;
  readonly slot: number;
  readonly name: string;
  readonly roster: readonly RosterLine[];
  /** Starting slots still open, e.g. ["QB", "2 RB", "FLEX"]. */
  readonly needs: readonly string[];
  /** The draft is over, or this auction team has all its players: an open slot is then one
   * to fill from waivers. */
  readonly finished: boolean;
  /** A best ball league: no lineup to set, no waivers. */
  readonly bestBall: boolean;
  /** A rookie draft: only the new picks are known, so nothing is said about slots. */
  readonly rookie: boolean;
  /** The team laid out in the league's slots, for the "My team" sheet. */
  readonly sheet: TeamSheet;
}

/** What the Practice page needs to go on by hand from a followed draft. */
export interface ByHandOffer {
  /** The followed draft: a Sleeper draft id or an ESPN feed id. */
  readonly draftId: string;
  readonly slot: number;
}

export interface PanelView {
  /** The person's team is full and they have no pick left: the advice tab shows the team,
   * with this line about the grade under its title. Else null. */
  readonly yourTeam: { readonly line: string | null } | null;
  readonly connection: ConnectionView;
  /** False until the first board has arrived. */
  readonly hasBoard: boolean;
  /** True when the server or the platform says the board shown may be missing picks. */
  readonly boardBehind: boolean;
  readonly league: string | null;
  readonly teams: readonly TeamChoice[];
  readonly me: MyTeamView | null;
  /** By position, what to say where the person's team is at the league's limit. */
  readonly limits?: Readonly<Record<string, string>>;
  /** The chosen slot is not a team of this draft. */
  readonly slotProblem: string | null;
  readonly clock: ClockView | null;
  readonly advice: AdviceView;
  readonly odds: OddsView;
  /** False in an auction: with no pick order there is no "who lasts" to show. */
  readonly hasOdds: boolean;
  readonly opponents: OpponentsView;
  /** Things the person should know that belong to no tab. */
  readonly notices: readonly string[];
  /** Once the draft is over: the draft report (null while the draft is on). */
  readonly report: ReportView | null;
  /** Before a keeper league's draft: the keeper page's query string for this draft's
   * format (`?teams=12&lineup=1qb...`), so the panel can link to it; else null. */
  readonly keepers: string | null;
  /** While the board is behind in a draft that can be entered by hand (a snake with no
   * keepers, a team chosen): which draft and team to go on from. Else null. */
  readonly byHand: ByHandOffer | null;
  /** What the finder needs of the board (see `finder.ts`). */
  readonly finder: FinderBoard;
}

/** The board as the finder reads it: who has been taken, and a key that changes when a
 * new pick puts the person on the clock (null while they are not), which clears a
 * filter so that an old one can't hide the advice. */
export interface FinderBoard {
  readonly taken: readonly GoneHit[];
  /** The same players by the ids an option list uses (see `takenPlayers`). */
  readonly takenIds: ReadonlySet<string>;
  readonly mineKey: string | null;
}

/** Words shown in more than one place. */
const CHOOSE_FOR_ADVICE = "Choose your team to get pick advice.";
const CHOOSE_FOR_ODDS = "Choose your team to see who will last.";
const WAITING_FOR_BOARD = "Waiting for the board…";

// ------------------------------------------------------------------ connection

/** When the connection last changed and when the trouble began, with the time now
 * (all the same clock, ms): what the words about a lost connection count from. */
export interface ConnectionTiming {
  readonly now: number;
  readonly statusAt: number | null;
  readonly troubleSince: number | null;
}

/** "9 s", "2 min": a span of whole seconds, for "lost 9 s ago". */
export function spanWords(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return whole < 60 ? `${whole} s` : `${Math.floor(whole / 60)} min`;
}

/** How long ago, for "lost 9 s ago": a moment under a second. */
export function agoWords(seconds: number): string {
  return Math.floor(seconds) < 1 ? "a moment ago" : `${spanWords(seconds)} ago`;
}

/** Whole seconds from `since` to `now`, never below 0; null when `since` is unknown. */
export function secondsSince(since: number | null, now: number): number | null {
  return since === null ? null : Math.max(0, Math.floor((now - since) / 1000));
}

/** With a board on the panel, the words for a connection that is in trouble: how long
 * ago it was lost, when it tries next (counted down; "now" at 0 and while connecting),
 * and that the draft room is the place to check. */
function lostWords(wait: number | null, lostFor: number | null): string {
  const when = wait === null || wait <= 0 ? "now" : `in ${wait} s`;
  const ago = lostFor === null ? "Lost the connection" : `Connection lost ${agoWords(lostFor)}`;
  return `${ago}. Trying again ${when}. Check the draft room before you pick.`;
}

/** The same words in the two parts `ConnectionView.alert` and `counting` name. */
function lostParts(
  wait: number,
  lostFor: number | null,
): Pick<ConnectionView, "alert" | "counting"> {
  const again = `Trying again ${wait <= 0 ? "now" : `in ${wait} s`}.`;
  const lost = lostFor === null ? "" : `Lost ${agoWords(lostFor)}. `;
  return {
    alert: "Connection lost. Check the draft room before you pick.",
    counting: `${lost}${again}`,
  };
}

export function connectionView(
  status: ChannelStatus,
  hasBoard: boolean,
  timing?: ConnectionTiming,
): ConnectionView {
  const view = connectionBase(status, hasBoard, timing);
  const lostFor = timing === undefined ? null : secondsSince(timing.troubleSince, timing.now);
  return lostFor === null ? view : { ...view, lostFor };
}

/** Seconds left of a wait, counted from when the status came (never below 0); the
 * whole wait, at least 1, when no time came with it. */
function waitLeft(status: WaitingStatus, timing: ConnectionTiming | undefined): number {
  if (timing === undefined || timing.statusAt === null) {
    return Math.max(1, Math.round(status.retryInMs / 1000));
  }
  return Math.max(0, Math.ceil((timing.statusAt + status.retryInMs - timing.now) / 1000));
}

type WaitingStatus = Extract<ChannelStatus, { phase: "waiting" }>;

function waitingView(
  status: WaitingStatus,
  hasBoard: boolean,
  timing: ConnectionTiming | undefined,
  lostFor: number | null,
): ConnectionView {
  const left = waitLeft(status, timing);
  // The server closed on purpose to update (1001 going away, 1012 restart): say so
  // instead of showing a connection error. If it stays gone, the usual words take over.
  if (isUpdateClose(status.code) && (lostFor === null || lostFor < UPDATE_SAYS_FOR_S)) {
    return {
      tone: "busy",
      label: "Updating",
      detail: hasBoard
        ? "Updating, back in a few seconds. Check the draft room before you pick."
        : "Updating, back in a few seconds.",
      canRetry: true,
      needsSettings: false,
      retryLabel: "Try now",
    };
  }
  const counted = timing !== undefined && timing.statusAt !== null;
  const again = left <= 0 ? "Trying again now." : `Trying again in ${left} s.`;
  let detail = `${waitingReason(status.code)} ${again}`;
  if (hasBoard) {
    detail = counted
      ? lostWords(left, lostFor)
      : `Lost the connection. Trying again in ${left} s; the board below may be behind.`;
  }
  const split = hasBoard && counted ? lostParts(left, lostFor) : {};
  return {
    tone: "problem",
    label: "Reconnecting",
    detail,
    canRetry: true,
    needsSettings: false,
    retryLabel: "Try now",
    ...split,
  };
}

/** The server closes with 1001 or 1012 when it restarts, as an update does. */
function isUpdateClose(code: number | undefined): boolean {
  return code === 1001 || code === 1012;
}

/** How long "Updating" is believed; an update takes seconds, so after this a server
 * that is still gone is a problem, not an update. */
const UPDATE_SAYS_FOR_S = 90;

function connectionBase(
  status: ChannelStatus,
  hasBoard: boolean,
  timing?: ConnectionTiming,
): ConnectionView {
  const plain = { detail: null, canRetry: false, needsSettings: false };
  const lostFor = timing === undefined ? null : secondsSince(timing.troubleSince, timing.now);
  switch (status.phase) {
    case "idle":
      return { ...plain, tone: "busy", label: "Not connected" };
    case "connecting": {
      // A try after a drop, whatever number the channel counts it as.
      const again = status.attempt > 1 || lostFor !== null;
      // After a drop, with the old board still showing: say so while the try is on.
      const lost = again && hasBoard && lostFor !== null;
      const detail = lost ? lostWords(0, lostFor) : null;
      const label = again ? "Reconnecting" : "Connecting";
      const retry = lost ? { retryLabel: "Try now", ...lostParts(0, lostFor) } : {};
      return { ...plain, ...retry, detail, canRetry: detail !== null, tone: "busy", label };
    }
    case "open":
      return { ...plain, tone: "live", label: "Live" };
    case "waiting":
      return waitingView(status, hasBoard, timing, lostFor);
    case "stopped":
      return stoppedView(status.reason, status.detail);
  }
}

/** Why a try failed, from the websocket's close code, in words for the person. */
export function waitingReason(code: number | undefined): string {
  switch (code) {
    case 4429:
      return "Too many tries in a short time. Trying again by itself.";
    case 4503:
      return "Sleeper isn't answering right now.";
    case 4408:
      return "The connection is slow.";
    case 1001:
    case 1012:
    case 4000:
      return "We're restarting. This takes about a minute.";
    case undefined:
    case 1006:
      return "We can't connect. Check your internet.";
    default:
      return `The connection was lost. (${code})`;
  }
}

/** The connection once the channel has stopped, by why it stopped. */
function stoppedView(reason: StopReason, detail: string): ConnectionView {
  const plain = { detail: null, canRetry: false, needsSettings: false };
  switch (reason) {
    case "finished":
      return { ...plain, tone: "ended", label: "Draft over" };
    case "unauthorized":
      return {
        tone: "problem",
        label: "Not signed in",
        detail: "You're not signed in any more. Open the settings and sign in again.",
        canRetry: true,
        needsSettings: true,
      };
    case "notFound":
      return {
        tone: "problem",
        label: "Not found",
        detail:
          "We can't find this draft, or the team you chose is not in it. Sleeper: check the draft's link (sleeper.com/draft/nfl/…). ESPN: open Settings and tap the draft again.",
        canRetry: true,
        needsSettings: false,
        chooseAnother: true,
      };
    case "refused":
      return {
        tone: "problem",
        label: "Update needed",
        detail: "This version is too old. Update the extension.",
        canRetry: true,
        needsSettings: false,
      };
    case "gaveUp":
      return {
        tone: "problem",
        label: "Offline",
        detail: "We couldn't connect after several tries. Check your internet, then try again.",
        canRetry: true,
        needsSettings: true,
      };
    case "unconfigured":
      return {
        tone: "problem",
        label: "Not set up",
        detail: `${detail || "Nothing is set up yet."} Open the settings to connect.`,
        canRetry: false,
        needsSettings: true,
      };
    case "reload":
      return {
        ...plain,
        tone: "problem",
        label: "Reload needed",
        detail: "Handcuff was updated. Reload this page to reconnect.",
      };
    case "stopped":
      return { ...plain, tone: "busy", label: "Not connected" };
  }
}

// ------------------------------------------------------------------ the board

function managers(snapshot: DraftSnapshot): Map<string, Manager> {
  return new Map(snapshot.context.managers.map((manager) => [manager.platformId, manager]));
}

export function teamChoices(snapshot: DraftSnapshot): TeamChoice[] {
  const byId = managers(snapshot);
  const out: TeamChoice[] = [];
  for (const [managerId, slot] of slotsByManager(snapshot.context)) {
    out.push({ slot, name: managerName(byId.get(managerId), slot) });
  }
  return out.sort((a, b) => a.slot - b.slot);
}

const POSITION_ORDER: readonly string[] = ["QB", "RB", "WR", "TE", "K", "DEF", "DL", "LB", "DB"];

/** The positions a team's row always names, so that one it lacks stands out. */
const ALWAYS_COUNTED: readonly string[] = ["QB", "RB", "WR", "TE"];

function rosterCounts(team: TeamState | undefined): PositionCount[] {
  const counts = POSITION_ORDER.map((position) => ({
    position,
    count: team?.positionCounts[position as Position] ?? 0,
  }));
  if (counts.every((one) => one.count <= 0)) return [];
  return counts.filter((one) => one.count > 0 || ALWAYS_COUNTED.includes(one.position));
}

function rosterSummary(counts: readonly PositionCount[]): string {
  const parts = counts.filter((one) => one.count > 0).map((one) => `${one.position} ${one.count}`);
  return parts.length === 0 ? "No picks yet" : parts.join(" · ");
}

function myTeam(snapshot: DraftSnapshot, slot: number, managerId: string): MyTeamView {
  const teams = snapshot.context.settings.teams;
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  const needs: string[] = [];
  const rookie = rookieDraft(snapshot.context);
  for (const [slotKey, open] of Object.entries(
    rookie || team === undefined ? {} : openNow(snapshot, team),
  )) {
    if (slotKey === "BN" || open === undefined) continue;
    if (open > 0) needs.push(open === 1 ? slotName(slotKey) : `${open} ${slotName(slotKey)}`);
  }
  return {
    season: snapshot.context.season,
    slot,
    name: managerName(managers(snapshot).get(managerId), slot),
    roster: (team?.entries ?? []).map((entry) => ({
      name: entry.player.name,
      position: entry.player.position,
      pick: entry.pickNo === null ? null : pickLabel(entry.pickNo, teams),
      keeper: entry.isKeeper,
    })),
    needs,
    // A full auction team waits for the others: what is open comes from waivers.
    finished:
      snapshot.status === "complete" ||
      (snapshot.context.settings.draftType === "auction" &&
        (team?.entries.length ?? 0) >= teamSize(snapshot.context)),
    bestBall: snapshot.context.bestBall,
    rookie,
    sheet: teamSheet(snapshot, team),
  };
}

// ------------------------------------------------------------------ the clock

export const NIGHT_WORDS = "Paused until";
const LONGEST_PICK_MS = 60 * 86_400_000;

/** "Paused until 8:00 AM · " while a slow draft stands still for the night, in the
 * person's own time zone; "" at any other time. */
function nightWords(snapshot: DraftSnapshot & { readonly pause?: NightPause }, nowMs: number) {
  const timer = snapshot.context.settings.pickTimerSeconds;
  if (snapshot.pause === undefined || timer === null || !(timer > 0)) return "";
  const until = pausedUntil(nowMs, snapshot.pause);
  if (until === null) return "";
  const time = new Date(until).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `${NIGHT_WORDS} ${time} · `;
}

/** Seconds left for the pick on the clock, estimated: the server passes on no clock
 * of the platform's, so this counts from when the last pick was made (the platform's
 * time for it, when it gave one) or else was seen, less the nights it stood still. */
export function estimateSecondsLeft(
  snapshot: DraftSnapshot & { readonly pause?: NightPause },
  nowMs: number,
): number | null {
  const timer = snapshot.context.settings.pickTimerSeconds;
  if (snapshot.status !== "drafting" || timer === null || !(timer > 0)) return null;
  // A keeper league's board already holds the keepers' picks, later rounds included,
  // and theirs are not the picks the clock runs from.
  const upTo = snapshot.onTheClock?.pickNo ?? Number.POSITIVE_INFINITY;
  // Not `findLast`: older iPhones lack it, and the build doesn't translate methods (#1223).
  const last = snapshot.picks.filter((pick) => !pick.isKeeper && pick.pickNo < upTo).at(-1);
  const startText =
    last === undefined ? snapshot.context.startTime : (last.pickedAt ?? last.observedAt);
  if (startText === null || startText === undefined) return null;
  const start = Date.parse(startText);
  if (!Number.isFinite(start)) return null;
  // A pick this old says nothing, and no night need be counted for it.
  if (nowMs - start > LONGEST_PICK_MS) return null;
  const still = snapshot.pause === undefined ? 0 : pausedMs(start, nowMs, snapshot.pause);
  const left = timer - (nowMs - start - still) / 1000;
  // Past zero (autopick is about to fire, or our clock is off) or far beyond the
  // timer (their clock or ours is wrong): say nothing instead of something false.
  if (left < 0 || left > timer + 5) return null;
  return Math.floor(left);
}

function clockView(
  snapshot: DraftSnapshot,
  managerId: string | null,
  nowMs: number,
  auction: { readonly choosing: number | null; readonly lastBid: LastBid | null },
): ClockView | null {
  if (snapshot.status === "complete") {
    return { mode: "complete", headline: "Draft complete", sub: "", secondsLeft: null };
  }
  if (snapshot.status === "pre_draft") return preDraftClock(snapshot, managerId, nowMs);
  const up = snapshot.onTheClock;
  if (snapshot.context.settings.draftType === "auction") {
    return auctionClock(snapshot, managerId, auction.choosing, auction.lastBid);
  }
  if (up === null) return noOrderClock(snapshot);
  return pickClock(snapshot, up, managerId, nowMs);
}

/** "1 pick made", "30 picks made". */
function countOf(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** In an auction with nobody up: whose turn it is to put a player up, from the draft's
 * word on it (`choosing`, a board column), said in the clock's words. Nothing for a
 * paused or finished draft, an unknown turn or a team with no spot left to fill. */
function nominatingWords(
  snapshot: DraftSnapshot,
  managerId: string | null,
  choosing: number | null,
): { readonly mine: boolean; readonly headline: string } | null {
  if (choosing === null || snapshot.status !== "drafting") return null;
  const chooser = snapshot.context.slotToManagerId[String(choosing)];
  if (chooser === undefined) return null;
  if (chooser === managerId) {
    const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
    const spots = Object.values(snapshot.context.roster.slots).reduce((sum, n) => sum + n, 0);
    if (team !== undefined && team.entries.length >= spots) return null;
    return { mine: true, headline: "Your turn to nominate" };
  }
  const name = managerName(managers(snapshot).get(chooser), choosing);
  return { mine: false, headline: `${name} is nominating` };
}

/** The clock of a board without an order. */
function noOrderClock(snapshot: DraftSnapshot): ClockView {
  return {
    mode: "noOrder",
    headline: snapshot.status === "paused" ? "Draft paused" : "Draft in progress",
    sub: countOf(snapshot.picksMade, "pick made", "picks made"),
    secondsLeft: null,
  };
}

/** The latest sale in words, and whether the player went to the person. */
function saleWords(
  snapshot: DraftSnapshot,
  sale: DraftPick,
  managerId: string | null,
  lastBid: LastBid | null,
): { readonly mine: boolean; readonly words: string } {
  const { name } = sale.player;
  const price = sale.auctionAmount === null ? "" : ` for $${sale.auctionAmount}`;
  const buyer = snapshot.context.slotToManagerId[String(sale.draftSlot)];
  if (managerId !== null && buyer === managerId) {
    return { mine: true, words: `You got ${name}${price}` };
  }
  const by = managerName(sale.manager, sale.draftSlot);
  const tried = lastBid !== null && lastBid.name === name && lastBid.most > 0;
  const stopped = tried ? `. You stopped at $${lastBid.most}` : "";
  return { mine: false, words: `${name} to ${by}${price}${stopped}` };
}

/** The person's own money, where the board knows it. */
function moneyOf(snapshot: DraftSnapshot, managerId: string | null): Pick<ClockView, "money"> {
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  if (team === undefined || team.budgetLeft === null) return {};
  return { money: { left: team.budgetLeft, spots: team.rosterSpotsLeft } };
}

/** The clock of an auction: which sale it is or whose turn it is to put a player up, how
 * the last sale went, and the person's money, always in the same place. */
function auctionClock(
  snapshot: DraftSnapshot,
  managerId: string | null,
  choosing: number | null,
  lastBid: LastBid | null,
): ClockView {
  const sold = snapshot.picks.filter((pick) => !pick.isKeeper); // keepers were not bid on
  const latest = latestSale(snapshot);
  const sale = latest === undefined ? null : saleWords(snapshot, latest, managerId, lastBid);
  const sub = sale?.words ?? "Nobody sold yet";
  const same = { secondsLeft: null, ...moneyOf(snapshot, managerId) };
  if (snapshot.status === "paused") {
    return { ...same, mode: "noOrder", headline: "Draft paused", sub };
  }
  const nominating = nominatingWords(snapshot, managerId, choosing);
  if (nominating?.mine === true) {
    const turn = `nominate-${snapshot.picksMade}`;
    // Beside "Your turn" a bare sale would read as part of it.
    const last = sale === null || sale.mine ? sub : `Last sale: ${sale.words}`;
    return { ...same, mode: "mine", headline: nominating.headline, sub: last, turn };
  }
  if (latest !== undefined && sale?.mine === true) {
    const price = latest.auctionAmount === null ? "" : `Yours for $${latest.auctionAmount}`;
    const headline = `You got ${latest.player.name}`;
    return { ...same, mode: "noOrder", headline, sub: price, won: true };
  }
  const headline = nominating?.headline ?? `Sale ${sold.length + 1}`;
  return { ...same, mode: "noOrder", headline, sub };
}

/** "Sat, Aug 28, 7:00 PM", in the device's own time zone. */
export function startDate(start: number): string {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(start);
}

const DAY_SECONDS = 86_400;

/** The wait for a draft: how long to its start time, or the date when that is more than
 * a day off. `nowMs` is already corrected for a device whose clock is wrong. */
function preDraftClock(
  snapshot: DraftSnapshot,
  managerId: string | null,
  nowMs: number,
): ClockView {
  const { settings, startTime, slotToManagerId } = snapshot.context;
  const mine = managerId === null ? null : turnOf(snapshot, managerId);
  const noOrder = settings.draftType !== "auction" && Object.keys(slotToManagerId).length === 0;
  const first =
    mine?.nextPickNo === null || mine?.nextPickNo === undefined
      ? ""
      : `Your first pick is ${pickLabel(mine.nextPickNo, settings.teams)}`;
  const sub = noOrder ? "Draft order not set yet" : first;
  const wait = { mode: "preDraft", secondsLeft: null } as const;
  const start = startTime === null ? Number.NaN : Date.parse(startTime);
  if (!Number.isFinite(start)) return { ...wait, headline: "Draft hasn't started", sub };
  const seconds = Math.ceil((start - nowMs) / 1000);
  if (seconds <= 0) {
    return {
      ...wait,
      headline: "Waiting for the draft to start",
      sub: "This page changes by itself.",
    };
  }
  if (seconds > DAY_SECONDS) return { ...wait, headline: `Starts ${startDate(start)}`, sub };
  return { ...wait, headline: "Starts in", sub, startSeconds: seconds };
}

/** The clock while a pick is up, as the person sees it: theirs, or how far off. */
function pickClock(
  snapshot: DraftSnapshot,
  up: UpcomingPick,
  managerId: string | null,
  nowMs: number,
): ClockView {
  const teams = snapshot.context.settings.teams;
  const picking = `${managerName(managers(snapshot).get(up.managerId), up.slot)} is picking`;
  const pickText = `Pick ${pickLabel(up.pickNo, teams)}`;
  const secondsLeft = estimateSecondsLeft(snapshot, nowMs);
  const night = nightWords(snapshot, nowMs);
  if (snapshot.status === "paused") {
    return { mode: "paused", headline: "Draft paused", sub: pickText, secondsLeft: null };
  }
  if (managerId === null) {
    return { mode: "waiting", headline: picking, sub: night + pickText, secondsLeft };
  }
  if (up.managerId === managerId) {
    return {
      mode: "mine",
      headline: "You're on the clock",
      sub: `${night}Round ${up.round}, pick ${up.roundPick} · ${ordinal(up.pickNo)} overall`,
      secondsLeft,
      turn: `pick-${up.pickNo}`,
    };
  }
  const mine = turnOf(snapshot, managerId);
  if (mine === undefined || mine.nextPickNo === null || mine.picksBefore === null) {
    return {
      mode: "noPicksLeft",
      headline: "You have no picks left",
      sub: `${night}${pickText} · ${picking}`,
      secondsLeft,
    };
  }
  const before = mine.picksBefore;
  // Not at night: the picks stand still, and the line says until when.
  const wait = night === "" ? waitFor(snapshot, mine.nextPickNo, before, nowMs) : "";
  return {
    mode: "waiting",
    headline: before === 1 ? "You're up next" : `You're up in ${before} picks`,
    // What matters first: on a phone the line ends where the screen does (#1490).
    sub: `${night}${wait}Yours is ${pickLabel(mine.nextPickNo, teams)} · ${picking}`,
    secondsLeft,
    picksBefore: before,
  };
}

/** "About 5 minutes · ", or "" where no time should be said. */
function waitFor(snapshot: DraftSnapshot, pickNo: number, before: number, nowMs: number) {
  const turn = `${snapshot.context.draftId} ${pickNo}`;
  const words = steadied(turn, waitWords(snapshot, before, nowMs), nowMs);
  return words === null ? "" : `${words} · `;
}

function turnOf(snapshot: DraftSnapshot, managerId: string) {
  return snapshot.turns.find((turn) => turn.managerId === managerId);
}

// ------------------------------------------------------------------ advice

/** The positions each starting slot takes (the backend's `RosterSlot.eligible`). */
const SLOT_TAKES: Readonly<Record<string, readonly string[]>> = {
  FLEX: ["RB", "WR", "TE"],
  WRRB_FLEX: ["RB", "WR"],
  REC_FLEX: ["WR", "TE"],
  SUPER_FLEX: ["QB", "RB", "WR", "TE"],
  IDP_FLEX: ["DL", "LB", "DB"],
};

/** A starting slot of the person's lineup, still open, that this bench option could
 * fill: the advice keeps it open because it expects a better player there later, so
 * he counts as a backup, but "backup" alone would read as if the slot were full. */
function openSlotFor(option: Option, openSlots: readonly string[]): string | null {
  if (option.role === "starter" || option.position === null) return null;
  const position = option.position;
  return (
    openSlots.find((slot) => slot === position || (SLOT_TAKES[slot] ?? []).includes(position)) ??
    null
  );
}

function roleOf(option: Option, openSlots: readonly string[]): string {
  if (option.role === "starter") {
    const slot = option.slot === null ? "" : ` at ${slotName(option.slot)}`;
    return `Starts${slot}`;
  }
  const open = openSlotFor(option, openSlots);
  if (open !== null) return `Could start at ${slotName(open)}`;
  const position = option.position ?? "";
  if (option.depth === null) return `Bench ${position}`.trim();
  return `${ordinal(option.depth)} backup ${position}`.trim();
}

/** How many of each slot a team has open. */
type TeamOpen = Readonly<Record<string, number | undefined>>;

function starterReason(option: Option, teamOpen: TeamOpen | null, roleShown: boolean) {
  const slot = option.slot === null ? "your lineup" : `your ${slotName(option.slot)} slot`;
  if (option.replaces !== null && option.replaces !== "") {
    return `Starts in ${slot}, moving ${option.replaces} to the bench.`;
  }
  if (option.slot !== null && teamOpen !== null && !((teamOpen[option.slot] ?? 0) > 0)) {
    return `Good enough to start at ${slotName(option.slot)}.`;
  }
  return roleShown ? null : `Fills ${slot}.`;
}

/** What he would do on the team. `teamOpen`: the slots the team list beside it shows as
 * open, or null when no list is shown. The advice may hold a slot open that the list shows
 * filled (it expects better than the player in it), so "fills" is only said of an open one.
 * `roleShown`: the card already says where he starts, so nothing that only repeats it is
 * said. */
function roleReason(
  option: Option,
  openSlots: readonly string[],
  teamOpen: TeamOpen | null = null,
  roleShown = false,
): string | null {
  if (option.role === "starter") return starterReason(option, teamOpen, roleShown);
  const position = option.position ?? "player";
  const open = openSlotFor(option, openSlots);
  if (open !== null) {
    const better = open === position ? `a better ${position}` : "a better player for that slot";
    return `Could fill your open ${slotName(open)} slot, but ${better} is expected later, so he is counted as a backup.`;
  }
  // The card's tag says "1st backup WR" already.
  if (roleShown && option.depth !== null) return null;
  if (option.depth === null) return `Bench depth at ${position}.`;
  return `Bench depth: your ${ordinal(option.depth)} backup ${position}.`;
}

/** From this chance to last (in whole percent, as shown), the best option is said to
 * be in no hurry. */
const SURE_TO_LAST = 90;

/** From this chance to last (whole percent, as shown) an option is "likely to last". */
const LIKELY_TO_LAST = 65;

/** The chances (whole percent, as shown) that are "about a coin flip". */
const COIN_FROM = 45;
const COIN_TO = 55;

/** In a toss-up, another player at least this many points of a percent less likely to
 * last is said to be likelier to be gone. */
const LIKELIER_GONE_BY = 10;

/** What `reasonsFor` also needs to know. */
export interface ReasonExtras {
  /** The options after the best one, in order (the first four are looked at). */
  readonly rest?: readonly Option[];
  /** The badge above says the first two are a toss-up. */
  readonly tossUp?: boolean;
  /** The card draws the level players side by side, each with his chance, so no sentence
   * says which of them is likelier to be gone. */
  readonly tilesShown?: boolean;
  /** The heading says he can wait, so his chance to last is said though a tile shows it. */
  readonly waits?: boolean;
  /** The band above says the lead over the next player. */
  readonly leadShown?: boolean;
  /** The card says the role: don't say which slot he starts in as well. */
  readonly roleShown?: boolean;
  /** The pick on the clock is the first of two in a row, so the chance is about the pick
   * after both. */
  readonly pair?: boolean;
  /** No pick can be named for the chance, only "your next turn" (an older server's
   * answer at the first of two picks). */
  readonly nextTurn?: boolean;
  /** Starting spots still open that the best pick does not fill, when it is worth
   * saying so (see `openSpots`); null or left out otherwise. */
  readonly open?: OpenSpots | null;
  /** The slots the team list shows as open (see `roleReason`). */
  readonly teamOpen?: TeamOpen | null;
  /** Nobody's picks were predicted, so no chance is said off the clock. */
  readonly unpredicted?: boolean;
  /** A rookie draft: no word about starting slots or depth. */
  readonly rookie?: boolean;
  /** On an early pick, the sentence about a level running back, receiver or tight end:
   * said in place of the reason about the slot. */
  readonly asGood?: string | null;
}

/** QB, RB, WR and TE spots still open late in the draft, which the best pick leaves
 * open. `rival` is an option at one of them who is level with the best (a toss-up). */
export interface OpenSpots {
  readonly positions: readonly string[];
  readonly rival: { readonly name: string; readonly position: string } | null;
}

/** The spots a position-only starting slot can be for. FLEX, K and DEF are not said. */
const SAID_SPOTS: readonly string[] = ["QB", "RB", "WR", "TE"];

/** More picks than open starting spots plus this left: no hurry about an open spot. */
const SPARE_PICKS = 3;

/** Why the advice passes over a starting spot that is still open: only on a final
 * answer for the person's turn, when the best pick fills no open starting slot, a QB,
 * RB, WR or TE spot is open, and the picks left (this one included) are no more than
 * the open starting spots and `SPARE_PICKS`. */
export function openSpots(
  best: Option,
  options: readonly Option[],
  open: Readonly<Record<string, number | undefined>>,
  picksLeft: number,
  planned = false,
): OpenSpots | null {
  if (best.role === "starter") return null;
  const positions = SAID_SPOTS.filter((position) => (open[position] ?? 0) > 0);
  if (positions.length === 0) return null;
  const spots = Object.entries(open).reduce(
    (sum, [slot, n]) => (slot === "BN" ? sum : sum + (n ?? 0)),
    0,
  );
  if (picksLeft > spots + SPARE_PICKS) return null;
  const rival = options.find(
    (option, index) =>
      index > 0 &&
      option.position !== null &&
      positions.includes(option.position) &&
      option.behindBest !== null &&
      option.behindBest <= tossUpLine(planned),
  );
  return {
    positions,
    rival:
      rival === undefined || rival.position === null
        ? null
        : { name: rival.name, position: rival.position },
  };
}

/** "WR" / "WR and TE" / "QB, WR and TE". */
function listed(words: readonly string[]): string {
  if (words.length < 2) return words.join("");
  return `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}

/** The reason that says an open spot is being passed over, and why that is all right. */
export function openSpotReason(open: OpenSpots): string {
  if (open.rival !== null) {
    return `${open.rival.position} is still open: ${open.rival.name} is as good a pick.`;
  }
  const [only] = open.positions;
  if (open.positions.length === 1 && only !== undefined) {
    return `${only} is still open, but no ${only} left helps your team more than this pick.`;
  }
  return `${listed(open.positions)} are still open, but nobody left there helps your team more than this pick.`;
}

/** The "nothing better is at risk" sentence may only be said when each of the next four
 * options is itself likely to last: else one of them could be gone by the next pick. */
function nothingBetterAtRisk(runnerUp: Option | undefined, rest: readonly Option[] | undefined) {
  const next = (rest ?? (runnerUp === undefined ? [] : [runnerUp])).slice(0, 4);
  return next.every(
    (option) => option.stays !== null && Math.round(option.stays * 100) >= LIKELY_TO_LAST,
  );
}

/** The chance the best option is still there at the following pick, in words that fit
 * the number shown. Each sentence opens with a part that says the chance and the pick by
 * itself, so a narrow card shows both on its first line. */
function staysReason(
  stays: number,
  runnerUp: Option | undefined,
  followingLabel: string | null,
  extra: ReasonExtras,
): string {
  const next = followingLabel ?? (extra.nextTurn === true ? "your next turn" : "your next pick");
  const pair = extra.pair === true ? ", after your two picks" : "";
  // The bands go by the percent shown, so the words always fit the number.
  const shown = Math.round(stays * 100);
  if (shown < 1) return `Almost sure to be gone by ${next}${pair}.`;
  const likely = `${percent(stays)} likely to last to ${next}${pair}`;
  if (shown <= 35) return `Only ${likely}.`;
  if (shown >= SURE_TO_LAST && nothingBetterAtRisk(runnerUp, extra.rest)) {
    // The pick most worth making now is hardly at risk, so nothing else is more
    // at risk either: which of the two picks gets whom barely matters.
    return `${likely}. The order barely matters.`;
  }
  // In a toss-up he is one of several, not the best value.
  if (shown >= LIKELY_TO_LAST && extra.tossUp !== true)
    return `${likely}, but still the best value.`;
  if (shown >= COIN_FROM && shown <= COIN_TO) return `${likely}: about a coin flip.`;
  return `${likely}.`;
}

/** "Smith-Njigba", "St. Brown", "Harrison Jr."; a defense goes by its club ("Rams"). */
export function surname(name: string, position: string | null): string {
  const space = name.indexOf(" ");
  if (position === "DEF") return clubName(name);
  return space < 0 ? name : name.slice(space + 1);
}

/** The tie's one useful difference: which of the named players is likelier to be gone.
 * It breaks no tie in the order. Null when no chance differs enough, or isn't known. */
function goneSooner(
  best: Option,
  named: readonly Option[],
  followingLabel: string | null,
  extra: ReasonExtras,
): string | null {
  if (best.stays === null) return null;
  const at = Math.round(best.stays * 100) - LIKELIER_GONE_BY;
  const [soonest] = named
    .filter((option) => option.stays !== null && Math.round(option.stays * 100) <= at)
    .sort((a, b) => (a.stays ?? 0) - (b.stays ?? 0));
  if (soonest === undefined) return null;
  const next = followingLabel ?? (extra.nextTurn === true ? "your next turn" : "your next pick");
  return `${surname(soonest.name, soonest.position)} is likelier to be gone by ${next}.`;
}

/** The opening of a reason that says enough by itself: the chance and the pick ("Only 7%
 * likely to last to 3.12"), or what he adds; null for any other reason. */
export function leadPart(reason: string): string | null {
  const alone =
    /^(?:Adds [\d.,]+ points? to your team|[A-Z, and]+ (?:is|are) still open|Could fill your open \w+ slot)/;
  const opening = alone.exec(reason);
  if (opening !== null) return opening[0];
  const found =
    /^(?:Almost sure to be gone by|(?:Only )?[<>]?\d+% likely to last to) (?:\d+\.\d\d|your next (?:turn|pick))/.exec(
      reason,
    );
  return found?.[0] ?? null;
}

/** On the clock: the chance he lasts and, in a toss-up, who is likelier to be gone. */
function lastingReasons(
  best: Option,
  runnerUp: Option | undefined,
  followingLabel: string | null,
  planned: boolean,
  extra: ReasonExtras,
): string[] {
  const reasons: string[] = [];
  if (best.stays !== null && !(extra.tilesShown === true && extra.waits !== true))
    reasons.push(staysReason(best.stays, runnerUp, followingLabel, extra));
  if (extra.tossUp === true && extra.tilesShown !== true) {
    const options = [best, ...(extra.rest ?? (runnerUp === undefined ? [] : [runnerUp]))];
    const sooner = goneSooner(best, namedInTossUp(options, planned), followingLabel, extra);
    if (sooner !== null) reasons.push(sooner);
  }
  return reasons;
}

/** Off the clock: the chance he is there at the pick. */
function thereReasons(best: Option, pickLabelText: string | null, extra: ReasonExtras): string[] {
  // With nothing predicted every `pHere` is 1, which is no chance at all (#1576).
  if (extra.unpredicted === true) return [];
  const at = pickLabelText === null ? "your pick" : `your pick (${pickLabelText})`;
  const reasons = [`${percent(best.pHere)} to be there at ${at}.`];
  if (best.pTop !== null) {
    reasons.push(`${percent(best.pTop)} to be your best option when it comes.`);
  }
  return reasons;
}

/** Plain-word reasons for the best option, from the numbers behind its score. At
 * most three, the most decision-changing first. */
export function reasonsFor(
  best: Option,
  runnerUp: Option | undefined,
  onTheClock: boolean,
  followingLabel: string | null,
  pickLabelText: string | null,
  openSlots: readonly string[] = [],
  planned = false,
  extra: ReasonExtras = {},
): string[] {
  const reasons = onTheClock
    ? lastingReasons(best, runnerUp, followingLabel, planned, extra)
    : thereReasons(best, pickLabelText, extra);
  const role =
    extra.asGood ??
    (extra.rookie === true
      ? null
      : roleReason(best, openSlots, extra.teamOpen, extra.roleShown === true));
  if (role !== null) reasons.push(role);
  if (extra.open !== undefined && extra.open !== null) reasons.push(openSpotReason(extra.open));
  // A toss-up is said once, in its own badge; "x points ahead" would say the opposite.
  const said = extra.tossUp === true || extra.leadShown === true;
  const margin = said ? null : marginReason(best, runnerUp, onTheClock, planned);
  if (margin !== null) reasons.push(margin);
  return reasons.slice(0, 3);
}

/** How far the best option is ahead of the next one, or what the following pick is
 * still worth when the two are level. */
function marginReason(
  best: Option,
  runnerUp: Option | undefined,
  onTheClock: boolean,
  planned: boolean,
): string | null {
  if (runnerUp !== undefined && runnerUp.behindBest !== null && runnerUp.behindBest > 0) {
    const ahead = points(runnerUp.behindBest);
    // The planner's order counts season points of the finished team, and carries some
    // luck: a lead past the toss-up line is said in whole points, as "about".
    if (planned) {
      const far = runnerUp.behindBest > TOSS_UP_PLANNED_POINTS;
      // Here the toss-up badge is absent (between turns, a stale answer, a dynasty draft):
      // at or inside the line say "level", not a decimal.
      if (!far) {
        return `About level with ${runnerUp.name} once we play out the rest of the draft.`;
      }
      const said = far ? String(Math.round(runnerUp.behindBest)) : ahead;
      return `${far ? "About " : ""}${said} ${said === "1" ? "point" : "points"} a season better than ${runnerUp.name} once we play out the rest of the draft.`;
    }
    // A name such as "Omar Cooper Jr." brings its own full stop.
    const stop = runnerUp.name.endsWith(".") ? "" : ".";
    return `${ahead} ${ahead === "1" ? "point" : "points"} ahead of ${runnerUp.name}${stop}`;
  }
  if (planned) return "Comes out best when we play out the rest of the draft.";
  if (best.nextBest !== null && onTheClock) {
    return `Your following pick should still add about ${points(best.nextBest)}.`;
  }
  return null;
}

function confidenceWords(confidence: number): string {
  if (confidence >= 0.75) return "well supported";
  if (confidence >= 0.5) return "fairly sure";
  return "thin evidence";
}

function effectWords(finding: OptionFinding): string | null {
  const parts: string[] = [];
  const change = finding.pointsChange;
  if (Number.isFinite(change) && Math.abs(change) >= 0.005) {
    parts.push(`${change > 0 ? "+" : "-"}${Math.round(Math.abs(change) * 100)}% points`);
  }
  if (finding.games !== null && Number.isFinite(finding.games) && finding.games < 17) {
    parts.push(`about ${finding.games.toFixed(1).replace(/\.0$/, "")} of 17 games`);
  }
  return parts.length === 0 ? null : parts.join(", ");
}

/** The findings behind an option, in words: at most three, as the server ranked
 * them. Links that are not plain web addresses are dropped here too. */
export function findingViews(option: Option): FindingView[] {
  // A server from before findings existed sends none.
  const findings = (option.findings as readonly OptionFinding[] | undefined) ?? [];
  return findings.slice(0, 3).map((finding) => ({
    criterion: criterionName(finding.criterion),
    effect: effectWords(finding),
    summary: finding.summary.trim().slice(0, 600),
    confidence: confidenceWords(finding.confidence),
    links: finding.links
      .map(safeLink)
      .filter((link): link is { href: string; host: string } => link !== null)
      .slice(0, 3),
  }));
}

const NEWS_LABELS: Readonly<Record<NewsFlag["kind"], string>> = {
  injury: "Injury",
  depth_chart: "Depth chart",
  holdout: "Holdout",
  suspension: "Suspension",
  trade: "Trade",
  other: "News",
};

/** News on a player, in words (null when there is none). Links that are not plain
 * web addresses are dropped here too. */
export function newsView(flag: NewsFlag | undefined): NewsView | null {
  if (flag === undefined) return null;
  return {
    label: NEWS_LABELS[flag.kind] ?? "News",
    major: flag.severity === "major",
    summary: flag.summary.trim().slice(0, 300),
    links: flag.links
      .map(safeLink)
      .filter((link): link is { href: string; host: string } => link !== null)
      .slice(0, 3),
  };
}

function researchNote(served: ServedAdvice): string | null {
  const research = served.research;
  if (research === null || research === undefined) return null;
  if (research.used) {
    const newest = research.newest === null ? "" : `, newest from ${research.newest}`;
    return `Adjusted by research on ${countOf(research.players, "player", "players")}${newest}.`;
  }
  return research.reason === null || research.reason === undefined
    ? "We aren't using research here. These come from projections alone."
    : `We aren't using research here: ${research.reason}.`;
}

/** Advice with nothing in it, and why. */
function noAdvice(
  status: Exclude<AdviceView["status"], "ready">,
  reason: string,
  notes: readonly string[] = [],
): AdviceView {
  return {
    status,
    reason,
    fresh: true,
    title: "Advice",
    connectionLost: false,
    best: null,
    others: [],
    listed: [],
    oddsLabel: null,
    notes,
    auction: null,
    dynasty: null,
    plan: null,
    gone: null,
    goneName: null,
    fillDefenders: null,
    checking: false,
    pending: null,
    turn: null,
    landed: null,
  };
}

/** Why a tab has nothing for the person's team yet: the server said why, the draft
 * is over, or it is still coming. */
export const BEFORE_THE_DRAFT = "Your plan appears here once it is ready.";

function notHere(
  why: string | null,
  snapshot: DraftSnapshot,
  coming: string,
): { readonly status: "none" | "pending"; readonly reason: string } {
  if (why !== null) return { status: "none", reason: why };
  if (snapshot.status === "complete") return { status: "none", reason: "The draft is over." };
  // Once a team is picked, the plan for its first pick comes in a few seconds, before the
  // draft starts. Where none can come yet, the start can be days off: so no spinner.
  if (snapshot.status === "pre_draft") return { status: "none", reason: BEFORE_THE_DRAFT };
  return { status: "pending", reason: coming };
}

export const NOT_CALIBRATED =
  "How we count age and later seasons is a first estimate we haven't tested yet. The order uses this season only.";

export function dynastyBanner(view: DynastyView | null | undefined): DynastyBanner | null {
  if (view === null || view === undefined) return null;
  const title =
    view.kind === "rookie"
      ? "Rookie draft · rookies only"
      : view.pool === "veterans"
        ? "Dynasty startup · veterans only"
        : "Dynasty startup";
  return {
    title,
    calibrated: view.calibrated,
    note: view.calibrated ? null : NOT_CALIBRATED,
  };
}

/** A player's line in a dynasty draft: his age and his points over the next seasons. */
export function dynastyLineFor(
  view: DynastyView | null | undefined,
  playerId: string,
): string | null {
  if (view === null || view === undefined) return null;
  const player = view.players.find((one) => one.playerId === playerId);
  if (player === undefined) return null;
  const parts: string[] = [];
  if (player.age !== null) parts.push(`Age ${Math.floor(player.age)}`);
  if (player.seasons.length > 1) {
    const count = player.seasons.length;
    parts.push(`next ${count} seasons ${player.seasons.map((p) => Math.round(p)).join(", ")}`);
  }
  return parts.length === 0 ? null : parts.join(" · ");
}

/** The notes under the advice: what it leaves out, or stands on. */
function adviceNotes(served: ServedAdvice): string[] {
  const draft = served.advice;
  const notes: string[] = [];
  if (served.noOddsBecause !== null && served.noOddsBecause !== undefined) {
    notes.push(`Ranked by today's value only: ${served.noOddsBecause}.`);
  } else if (!draft.advice.lookedAhead && draft.advice.whyNotAhead) {
    notes.push(`Your following pick isn't counted: ${draft.advice.whyNotAhead}.`);
  }
  return [...notes, ...sourceNotes(served)];
}

/** What any advice, pick or auction, notes about where its numbers come from. */
function sourceNotes(served: ServedAdvice): string[] {
  const notes = projectionNotes(served);
  const unapplied = unappliedNote(served.projections.rulesNotApplied);
  if (unapplied !== null) notes.push(unapplied);
  const research = researchNote(served);
  if (research !== null) notes.push(research);
  const unknown = served.advice.rosterWithoutProjection.length;
  if (unknown > 0) {
    notes.push(`No projection for ${unknown} of your players; each counts as a free pickup.`);
  }
  return notes;
}

/** The part of the source notes about the projections themselves: the stand-in season,
 * the expert ranks mixed in, and how old the numbers are. The printed cheat sheet uses it too. */
export function projectionNotes(served: ServedAdvice): string[] {
  const notes: string[] = [];
  const standsInFor = served.projections.standsInFor;
  if (standsInFor !== null && standsInFor !== undefined) {
    const used = served.projections.season;
    if (served.projections.unread) {
      const whose = used === null ? "last season's" : `${used}'s`;
      notes.push(`We couldn't read the ${standsInFor} projections. Using ${whose} for now.`);
    } else {
      // A draft held before its season is projected (a mock draft months ahead).
      notes.push(
        `Using ${used ?? "last season's"} projections: ${standsInFor} projections are not out yet.`,
      );
    }
  }
  const ranks = served.projections.expertRanks;
  if (ranks !== null && ranks !== undefined) notes.push(expertRanksNote(ranks));
  const days = served.projections.daysOld;
  if (days !== null && days !== undefined) {
    notes.push(`These projections were read ${days} ${days === 1 ? "day" : "days"} ago.`);
  }
  return notes;
}

/** Sent only by a server that mixes FantasyPros' expert ranks into draft advice. */
function expertRanksNote(ranks: ExpertRanksUsed): string {
  if (!ranks.used) {
    const why = ranks.reason ?? "there are none";
    return `FantasyPros expert ranks not used (${why}): Sleeper's projections alone.`;
  }
  const share = Math.round(ranks.weight * 100);
  const dated = ranks.scraped === null ? "" : ` of ${ranks.scraped}`;
  return `Projections: Sleeper ${100 - share}%, FantasyPros expert ranks${dated} ${share}%.`;
}

/** The heading of the odds column: the chance to last to the following pick when on
 * the clock (if there are odds), else the chance to be there at the person's pick (if
 * the picks before it were predicted). */
function oddsLabelFor(
  onTheClock: boolean,
  hasOdds: boolean,
  mine: string | null,
  waiting: Waiting,
): string | null {
  if (onTheClock) {
    if (!hasOdds) return null;
    if (waiting.label === null) return waiting.nextTurn ? "There next turn" : "There next pick";
    return `There at ${waiting.label}`;
  }
  if (!hasOdds) return null;
  return mine === null ? "There at your pick" : `There at ${mine}`;
}

/** An option's NFL team: its own, else the one known for the player. */
function optionTeam(option: Option, nflTeams: ReadonlyMap<string, string>): string | null {
  return option.nflTeam ?? nflTeams.get(option.playerId) ?? null;
}

function auctionRow(
  option: AuctionOption,
  nflTeams: ReadonlyMap<string, string>,
  injury: InjuryLookup,
  dynasty: DynastyView | null | undefined = null,
): AuctionRow {
  return {
    playerId: option.playerId,
    name: option.name,
    position: option.position,
    nflTeam: option.nflTeam ?? nflTeams.get(option.playerId) ?? null,
    injury: injury(option.playerId),
    worth: option.worth,
    price: option.price,
    bidUpTo: option.bidUpTo,
    priceRange: priceRangeText(option),
    bargain: option.worth > option.price,
    dynastyLine: dynastyLineFor(dynasty, option.playerId),
  };
}

/** "$9–24" for a likely price with a range, else null (a cheap player, another
 * platform, or a server from before the range). */
function priceRangeText(option: AuctionOption): string | null {
  const { priceLow, priceHigh } = option;
  if (typeof priceLow !== "number" || typeof priceHigh !== "number") return null;
  if (priceHigh <= priceLow) return null;
  return `$${priceLow}–${priceHigh}`;
}

/** Everyone already drafted, under both names the server uses for a player: our key
 * (`sleeper:<id>`, in the advice and the picks) and, for a Sleeper key, the id inside
 * it, bare (the reports). Not the pick's `platformId`: on ESPN that is ESPN's own id, which the
 * reports don't use, and which can equal some other player's Sleeper id. */
export function takenPlayers(snapshot: DraftSnapshot): Set<string> {
  const taken = new Set<string>();
  for (const pick of snapshot.picks) {
    const key = pick.player.playerKey;
    taken.add(key);
    // Only a Sleeper key holds an id the reports use. An ESPN player we couldn't match
    // (`espn:<id>`) is in no report, and his bare ESPN id could be another player's.
    if (key.startsWith("sleeper:")) taken.add(bareId(key));
  }
  return taken;
}

const CATCHING_UP = "Working out your options…";

/** Advice or a report worked out before the latest pick can still name the player
 * that pick took. Until the new one comes, those players are left out: the panel
 * must never offer a player who is gone. Fresh answers are passed through as they are. */
function withoutTaken<T extends { readonly playerId: string }>(
  rows: readonly T[],
  fresh: boolean,
  taken: ReadonlySet<string>,
): readonly T[] {
  return fresh ? rows : rows.filter((row) => !taken.has(row.playerId));
}

/** How long past Sleeper's end of bidding a block is still shown. The sale's own
 * message is due by then: a block still there is one the page stopped telling. */
export const BLOCK_GRACE_MS = 5_000;

/** The player on the block as an option of the sheet: the listed one, or the row the
 * server sent for him when he ranks past the list (none from an older server). */
export function sheetOption(sheet: AuctionAdvice, playerId: string): AuctionOption | null {
  const key = `sleeper:${playerId}`;
  const is = (o: AuctionOption) => o.playerId === key || o.playerId === playerId;
  const sent = sheet.onBlock ?? null;
  return sheet.options.find(is) ?? (sent !== null && is(sent) ? sent : null);
}

/** Who holds the high bid: "by Team 2", "by you". */
function bidBy(block: AuctionBlock, snapshot: DraftSnapshot, mySlot: number | null): string {
  const slot = block.bidderSlot;
  if (slot === null) return "";
  if (slot === mySlot) return "by you";
  const managerId = snapshot.context.slotToManagerId[String(slot)];
  const manager = managerId === undefined ? undefined : managers(snapshot).get(managerId);
  return `by ${managerName(manager, slot)}`;
}

type Verdict = Pick<OnBlockView, "verdict" | "headline" | "detail" | "bidUpTo">;

/** A player with no row on the sheet. Only a server from before the rows (no `onBlock`
 * field at all) lets a number be worked out: he is worth no more to the person than the
 * last one listed. From any other server no number is made up, whoever leads. */
function offSheet(
  block: AuctionBlock,
  youLead: boolean,
  sheet: AuctionAdvice,
  snapshot: DraftSnapshot,
  team: TeamState | null,
  fresh: boolean,
): Verdict {
  const sent = (sheet as { onBlock?: AuctionOption | null }).onBlock;
  if (sent !== undefined) {
    // A row for somebody else is the last player's, and a sheet from before the last sale
    // was made without him: his own is on its way.
    if (sent !== null || !fresh) return noNumber(block, youLead, "Working out his price…", "");
    const why = ratesDefender(snapshot)
      ? "We have no projection for him, or we're still working it out"
      : unratedDefender(team);
    return noNumber(block, youLead, "No price for him", why);
  }
  const maxBid = team?.maxBid ?? null;
  const detail = notListed(sheet);
  if (youLead) {
    return { verdict: "lead", headline: `You lead at $${block.bid}`, detail, bidUpTo: null };
  }
  const most = sheet.options.at(-1)?.worth ?? 0;
  const cap = Math.min(most, maxBid ?? most);
  if (block.bid < cap) {
    return { verdict: "bid", headline: `Bid up to $${cap} at most`, detail, bidUpTo: cap };
  }
  return { verdict: "letGo", headline: "Let go", detail, bidUpTo: null };
}

/** The card with no number on it: `words` are its headline, or, under "You lead", the
 * first of the lines below. */
function noNumber(block: AuctionBlock, youLead: boolean, words: string, why: string): Verdict {
  if (!youLead) return { verdict: "letGo", headline: words, detail: why, bidUpTo: null };
  const detail = why === "" ? words : `${words}. ${why}`;
  return { verdict: "lead", headline: `You lead at $${block.bid}`, detail, bidUpTo: null };
}

/** False in a league that starts individual defenders, where the player with no row may
 * well be one. */
function ratesDefender(snapshot: DraftSnapshot): boolean {
  return defenderSpotsIn(snapshot.context.roster.slots) === 0;
}

function unratedDefender(team: TeamState | null): string {
  const needs = defenderNeeds(team?.openSlots ?? {});
  const rest = needs === null ? "Your defender spots are full." : `You still need ${needs}.`;
  return `We don't rate defenders. ${rest}`;
}

/** What is said about whom to put up once only defender spots are left and no player is
 * worth a dollar to the team. */
function defenderNomination(team: TeamState | null): string | null {
  const open = defenderSpotsIn(team?.openSlots ?? {});
  if (team === null || open === 0 || team.rosterSpotsLeft > open) return null;
  const needs = defenderNeeds(team.openSlots);
  return needs === null ? null : `Put up a defender you want: you still need ${needs}.`;
}

function notListed(sheet: AuctionAdvice): string {
  const most = sheet.options.at(-1)?.worth ?? 0;
  return most > 0 ? `Worth at most $${most} to you` : "He adds nothing to your team";
}

/** For a player who adds nothing while a starting spot he could fill is open: what that
 * means, so it doesn't read against "Need K" (#1510). Null with no such spot. */
function stillNeeded(
  block: AuctionBlock,
  position: Position | null,
  team: TeamState | null,
  openSlots: TeamOpen,
): string | null {
  if (position === null) return null;
  const slot = team === null ? null : openStarterFor(openSlots, position);
  if (team === null || slot === null) return null;
  const name = slotName(slot);
  const need = `No better than a free agent. You still need ${/^(RB|LB|IDP)/.test(name) ? "an" : "a"} ${name}`;
  // The next bid, said only while a dollar or two gets him and every spot keeps its dollar.
  const next = block.bid + 1;
  if (next > 2 || (team.maxBid ?? 0) < next) return `${need}.`;
  return `${need}, and $${next} is fine if you like ${position === "DEF" ? "it" : "him"}.`;
}

/** A player on the sheet: raise while the bid is under the most to bid on him (his
 * worth, no more than the team can bid now). */
function onSheet(
  block: AuctionBlock,
  youLead: boolean,
  option: AuctionOption,
  maxBid: number | null,
  team: TeamState | null,
  openSlots: TeamOpen,
): Verdict {
  const most = Math.min(option.bidUpTo, maxBid ?? option.bidUpTo);
  const capped = most < option.worth;
  if (youLead) {
    const detail =
      most > block.bid
        ? `If someone raises, bid up to $${most}`
        : `Worth $${option.worth} to you: let ${option.position === "DEF" ? "it" : "him"} go if someone raises`;
    return { verdict: "lead", headline: `You lead at $${block.bid}`, detail, bidUpTo: most };
  }
  if (block.bid < most) {
    const worth = capped
      ? `Worth $${option.worth} to you, more than you can bid`
      : `Worth $${option.worth} to you`;
    // A guess the bids have already passed says nothing more.
    const detail =
      block.bid > option.price ? worth : `${worth} · likely to go for $${option.price}`;
    return { verdict: "bid", headline: `Bid up to $${most}`, detail, bidUpTo: most };
  }
  // A team defense is "it" (#1490).
  const defense = option.position === "DEF";
  if (option.worth === 0) {
    const open = stillNeeded(block, option.position, team, openSlots);
    if (open !== null) {
      return { verdict: "letGo", headline: "No need to bid", detail: open, bidUpTo: most };
    }
  }
  const detail =
    option.worth === 0
      ? `${defense ? "It" : "He"} adds nothing to your team`
      : capped
        ? `You can bid at most $${most}`
        : `Past the $${option.worth} ${defense ? "it's" : "he's"} worth to you`;
  return { verdict: "letGo", headline: "Let go", detail, bidUpTo: most };
}

/** The block the draft page last told, while it can still be true: not past its end
 * (with some grace) and not a player the board has since sold. */
export function liveBlock(
  news: BlockNews | null,
  snapshot: DraftSnapshot,
  sleeperNow: number,
): AuctionBlock | null {
  const block = news?.block ?? null;
  if (block === null) return null;
  if (block.endsAt !== null && sleeperNow > block.endsAt + BLOCK_GRACE_MS) return null;
  const taken = takenPlayers(snapshot);
  if (taken.has(block.playerId) || taken.has(`sleeper:${block.playerId}`)) return null;
  return block;
}

function blockPlayer(
  option: AuctionOption | null,
  nflTeams: ReadonlyMap<string, string>,
): Pick<OnBlockView, "name" | "position" | "nflTeam"> {
  if (option === null) return { name: null, position: null, nflTeam: null };
  const nflTeam = option.nflTeam ?? nflTeams.get(option.playerId) ?? null;
  return { name: option.name, position: option.position, nflTeam };
}

/** In place of the name of a player with no row. */
function strangerName(sheet: AuctionAdvice, snapshot: DraftSnapshot, fresh: boolean): string {
  const sent = (sheet as { onBlock?: AuctionOption | null }).onBlock;
  if (sent === null && !fresh) return "Next player up";
  if (sent === null && !ratesDefender(snapshot)) return "A player we don't rate";
  // A row for somebody else is the last player's: his own, with his name, is on its way.
  if (sent) return "Next player up";
  return "A player not on our list";
}

/** The player up for bids, from what the draft page last said, against the sheet. */
function onBlockView(
  news: BlockNews | null,
  sheet: AuctionAdvice,
  snapshot: DraftSnapshot,
  managerId: string,
  nflTeams: ReadonlyMap<string, string>,
  sleeperNow: number,
  injury: InjuryLookup,
  fresh: boolean,
): OnBlockView | null {
  const block = liveBlock(news, snapshot, sleeperNow);
  if (block === null) return null;
  const mySlot = slotsByManager(snapshot.context).get(managerId) ?? null;
  const youLead = block.bidderSlot !== null && block.bidderSlot === mySlot;
  const option = sheetOption(sheet, block.playerId);
  const team = snapshot.teams.find((each) => each.managerId === managerId) ?? null;
  const maxBid = team?.maxBid ?? null;
  const verdict =
    option === null
      ? offSheet(block, youLead, sheet, snapshot, team, fresh)
      : onSheet(block, youLead, option, maxBid, team, team === null ? {} : openNow(snapshot, team));
  const left = block.endsAt === null ? null : Math.ceil((block.endsAt - sleeperNow) / 1000);
  const by = bidBy(block, snapshot, mySlot);
  return {
    playerId: block.playerId,
    injury: injury(block.playerId),
    ...blockPlayer(option, nflTeams),
    bid: block.bid,
    bidLine: `$${block.bid} ${by}`.trim(),
    bidBy: by,
    secondsLeft: left === null ? null : Math.max(0, left),
    stranger: strangerName(sheet, snapshot, fresh),
    likelyPrice: option?.price ?? null,
    ...verdict,
  };
}

/** Heat this far from 1 is worth a line: a room that has paid 10% (or more) over or
 * under the usual prices so far. */
const HEAT_SHOWN_PERCENT = 10;

/** What the room's heat (the server's `roomHeat`, 1 = usual prices) says, rounded to
 * 5%: null when it is near the usual prices. */
export function heatLine(heat: number): string | null {
  if (!Number.isFinite(heat)) return null;
  const off = Math.round(Math.abs(heat - 1) * 100);
  if (off < HEAT_SHOWN_PERCENT) return null;
  const percent = Math.round(off / 5) * 5;
  const way = heat > 1 ? "over" : "under";
  return `This draft pays about ${percent}% ${way} usual prices. The likely prices include that.`;
}

/** What is said when an auction's sheet could not be read (see `message-repair.ts`): the
 * advice for an auction is the sheet, so its absence must not read as "no picks left". */
export const AUCTION_UNREADABLE =
  "The auction prices couldn't be read. Reload the page or the extension.";

/** The sheet was left out of this answer because it could not be read. */
function auctionUnreadable(served: ServedAdvice): boolean {
  return (served as { auctionUnreadable?: boolean }).auctionUnreadable === true;
}

/** How many players were left off the sheet because their prices could not be read. */
function auctionItemsDropped(served: ServedAdvice): number {
  const n = (served as { auctionItemsDropped?: unknown }).auctionItemsDropped;
  return typeof n === "number" && n > 0 ? n : 0;
}

/** A row the server found past the list, with its player's status tag. */
export function pastRow(
  injured: ReadonlyMap<string, InjuryView>,
  option: AuctionOption,
): AuctionRow {
  return auctionRow(option, new Map(), () => injured.get(option.playerId) ?? null);
}

/** The status tag of everyone the advice has one for, listed or not. */
function injuredPlayers(served: ServedAdvice): ReadonlyMap<string, InjuryView> {
  const injury = injuryLookup(served);
  return new Map(
    Object.keys(served.injuries ?? {}).flatMap((id) => {
      const view = injury(id);
      return view === null ? [] : [[id, view] as const];
    }),
  );
}

/** An auction's advice: the person's budget, and each player's worth, likely price
 * and the most to bid. */
function auctionView(
  served: ServedAdvice,
  sheet: AuctionAdvice,
  snapshot: DraftSnapshot,
  nflTeams: ReadonlyMap<string, string>,
  moment: {
    readonly block: BlockNews | null;
    readonly sleeperNow: number;
    readonly myTurn: boolean;
  },
): AdviceView {
  const notes = [
    "Worth to you comes from the projections; likely prices from where players are drafted.",
  ];
  if (sheet.pricesMissing > 0) {
    const sales = sheet.pricesMissing === 1 ? "1 sale" : `${sheet.pricesMissing} sales`;
    notes.push(
      `The board has no price for ${sales}: budgets look fuller than they are, so prices run high.`,
    );
  }
  const dropped = auctionItemsDropped(served);
  if (dropped > 0) {
    notes.push(
      dropped === 1
        ? "1 player's price couldn't be read."
        : `${dropped} players' prices couldn't be read.`,
    );
  }
  notes.push(...sourceNotes(served));
  if (sheet.spotsLeft === 0) return noAdvice("none", "Your roster is full.", notes);
  if (sheet.options.length === 0) return noAdvice("none", "No players left to buy.", notes);
  const fresh = served.advice.engineVersion === snapshot.version;
  const taken = takenPlayers(snapshot);
  const injury = injuryLookup(served);
  const row = (option: AuctionOption): AuctionRow =>
    auctionRow(option, nflTeams, injury, served.dynasty);
  const rows = withoutTaken(sheet.options, fresh, taken);
  // Emptied only by the picks since: the new sheet is on its way.
  if (rows.length === 0) return noAdvice("pending", CATCHING_UP, notes);
  return {
    ...noAdvice("none", "", notes),
    status: "ready",
    reason: null,
    fresh,
    title: "Worth to you",
    dynasty: dynastyBanner(served.dynasty),
    auction: {
      maxBid: sheet.maxBid,
      othersMaxBid: Number.isFinite(sheet.othersMaxBid) ? sheet.othersMaxBid : null,
      heat: heatLine(sheet.roomHeat),
      rows: rows.map(row),
      injured: injuredPlayers(served),
      ...nominations(withoutTaken(sheet.nominate, fresh, taken).map(row), rows, row),
      nominateFirst: moment.myTurn,
      sold: soldView(snapshot, served.advice.managerId, (sale) =>
        managerName(sale.manager, sale.draftSlot),
      ),
      putUpWords: defenderNomination(
        snapshot.teams.find((each) => each.managerId === served.advice.managerId) ?? null,
      ),
      onBlock: onBlockView(
        moment.block,
        sheet,
        snapshot,
        served.advice.managerId,
        nflTeams,
        moment.sleeperNow,
        injury,
        fresh,
      ),
    },
  };
}

/** Players suggested to put up and buy when nothing drains the others. */
export const PUT_UP = 3;

/** The players to drain the others with, else (none) the ones worth most to the team
 * (`rows`, most worth first) to put up and buy. */
function nominations(
  nominate: readonly AuctionRow[],
  rows: readonly AuctionOption[],
  row: (option: AuctionOption) => AuctionRow,
): { readonly nominate: readonly AuctionRow[]; readonly putUp: readonly AuctionRow[] } {
  if (nominate.length > 0) return { nominate, putUp: [] };
  const wanted = rows.filter((option) => option.worth >= 1).slice(0, PUT_UP);
  return { nominate, putUp: wanted.map(row) };
}

const WAITS_LONGEST: ReadonlySet<string | null> = new Set(["K", "DEF"]);

/** The options left of an answer for an earlier board. When picks come fast, everyone
 * at its top can be gone while its kickers and defenses, whom nobody takes yet, are
 * still there. They never lead what is left unless they led the answer itself: "Brandon
 * Aubrey so far" in round 4 would only say that the others were taken. */
function stillOpen(
  options: readonly Option[],
  fresh: boolean,
  taken: ReadonlySet<string>,
): readonly Option[] {
  const left = withoutTaken(options, fresh, taken);
  const late = (option: Option | undefined) => WAITS_LONGEST.has(option?.position ?? null);
  if (fresh || late(options[0]) || !late(left[0])) return left;
  // Their gaps were measured from the others who are gone, so none is given.
  const after = left.filter(late).map((option) => ({ ...option, behindBest: null }));
  return [...left.filter((option) => !late(option)), ...after];
}

/** Options with "behind the best" measured from the first of them, which is the
 * best that is left once taken players are dropped. */
function rebased(options: readonly Option[]): readonly Option[] {
  const base = options[0]?.behindBest ?? null;
  if (base === null || base === 0) return options;
  return options.map((option) => ({
    ...option,
    behindBest:
      option.behindBest === null ? null : Math.round((option.behindBest - base) * 10) / 10,
  }));
}

/** The best option, as the card at the top shows it. */
function bestPick(
  first: Option,
  served: ServedAdvice,
  injury: InjuryLookup,
  news: NewsFlag | undefined,
  nflTeams: ReadonlyMap<string, string>,
  said: {
    readonly openSlots: readonly string[];
    readonly reasons: readonly string[];
    readonly tossUp: string | null;
    readonly band: LeadBand | null;
    readonly level: readonly string[];
    readonly early: string | null;
  },
): BestPick {
  return {
    playerId: first.playerId,
    injury: injury(first.playerId),
    name: first.name,
    position: first.position,
    nflTeam: optionTeam(first, nflTeams),
    projectedPoints: first.points,
    teamValue: first.teamValue,
    role: roleOf(first, said.openSlots),
    band: said.band,
    level: said.level,
    reasons: said.reasons,
    findings: findingViews(first),
    news: newsView(news),
    dynastyLine: dynastyLineFor(served.dynasty, first.playerId),
    tossUp: said.tossUp,
    early: said.early,
  };
}

/** From this chance to be there at the person's pick (whole percent, as shown) a
 * player is "likely yours": nobody further down the list is needed. */
export const LIKELY_YOURS = 75;

/** The rows the short list always opens with, ranked 1 to 3. */
export const PLAN_ROWS = 3;

/** Under this chance (whole percent, as shown) one of the first three gets no row: he
 * is named in one line at the bottom of the card instead. */
export const LIKELY_GONE_UNDER = 5;

/** What that line opens with. */
export const GONE_BY_THEN = "Likely gone by then:";

/** Above the one player set apart from the first three. */
export const IF_GONE = "If those three are gone, likely still there:";

/** Under the short list, when the whole-draft check will run on the person's turn. */
export const FIRST_LOOK_NOTE =
  "On your turn we check the rest of the draft, which can put another of these first.";

/** Which options (indexes, in order) the short list holds, which of them is the
 * likely one, and which of the first three are left out. `chances` are the odds as
 * shown, in whole percent, in the advice's order. The likely one is the first of all of
 * them at `LIKELY_YOURS`, and is always in the list.
 *
 * With all of the first `PLAN_ROWS` at `LIKELY_GONE_UNDER` or more the list is those,
 * then the likely one if he is a later one; `apart` is true when his rank is not the
 * next one. Else those under it are `unlikely`, and the list is the first `PLAN_ROWS`
 * of everybody at it or more, the likely one taking the last place if he is further
 * down. */
export function planOf(chances: readonly number[]): {
  rows: number[];
  likely: number | null;
  apart: boolean;
  unlikely: number[];
} {
  const all = chances.map((_, index) => index);
  const reachable = all.filter((index) => (chances[index] ?? 0) >= LIKELY_GONE_UNDER);
  const top = all.slice(0, PLAN_ROWS);
  const unlikely = top.filter((index) => !reachable.includes(index));
  const likely = all.find((index) => (chances[index] ?? 0) >= LIKELY_YOURS) ?? null;
  const whole = unlikely.length === 0;
  const rows = whole ? top : reachable.slice(0, PLAN_ROWS);
  if (likely !== null && !rows.includes(likely)) {
    // Past the whole first three he comes fourth; else he takes the last place.
    rows.splice(whole ? PLAN_ROWS : PLAN_ROWS - 1, 1, likely);
  }
  return { rows, likely, apart: whole && likely !== null && likely > PLAN_ROWS, unlikely };
}

/** Whether the server's whole-draft check will run in this draft (see `not_planned` in
 * backend/src/ontheclock/sessions/planning.py): only a snake redraft, mock included,
 * without keepers or best ball. */
export function wholeDraftCheckRuns(context: DraftSnapshot["context"]): boolean {
  return (
    context.settings.draftType === "snake" &&
    (context.leagueKind === "redraft" || context.leagueKind === "mock") &&
    context.keepers.length === 0 &&
    !context.bestBall
  );
}

/** The short list and the table that follows it, from the rows in order (ranked from
 * 1); null when there is no list to give (no odds). */
function planView(
  rows: readonly OptionRow[],
  checkRuns: boolean,
): { plan: PlanView; rest: OptionRow[] } | null {
  const chances: number[] = [];
  for (const row of rows) {
    if (row.chance === null) return null;
    chances.push(Math.round(row.chance * 100));
  }
  const { rows: indexes, likely, apart, unlikely } = planOf(chances);
  if (chances.length === 0) return null;
  const inPlan = new Set(indexes);
  const marked = likely === null ? null : indexes.indexOf(likely);
  return {
    plan: {
      heading: "First look",
      rows: indexes.map((index) => rows[index] as OptionRow),
      likely: marked,
      afterLabel:
        indexes.length === 0 ? "All options" : indexes.length === 1 ? "After him" : "After them",
      apart: apart ? indexes.length - 1 : null,
      note: checkRuns && indexes.length > 0 ? FIRST_LOOK_NOTE : null,
      unlikely: unlikely.map((index) => (rows[index] as OptionRow).name),
    },
    rest: rows.filter((_, index) => !inPlan.has(index)),
  };
}

/** The line for the player who was first in the plan and was taken since: said for
 * the next `GONE_PICKS` picks (this one and the ones after), until the person's turn
 * (the caller), and not if the pick was undone. */
export const GONE_PICKS = 3;

function goneLine(
  gone: DraftState["gone"],
  snapshot: DraftSnapshot,
  managerId: string,
): string | null {
  if (gone === null || gone.managerId !== managerId) return null;
  const pick = snapshot.picks.find((candidate) => candidate.pickNo === gone.pickNo);
  if (pick === undefined || !pickIds(pick).includes(gone.playerId)) return null;
  const made = snapshot.picks.filter((one) => !one.isKeeper);
  const latest = made.reduce((most, one) => Math.max(most, one.pickNo), 0);
  if (latest - gone.pickNo >= GONE_PICKS) return null;
  // The plan he was first in was for a pick the person has since made.
  const since = (one: DraftPick) =>
    !one.isKeeper && one.pickNo > gone.pickNo && one.manager.platformId === managerId;
  if (snapshot.picks.some(since)) return null;
  const team = managerName(managers(snapshot).get(pick.manager.platformId), pick.draftSlot);
  const label = pickLabel(pick.pickNo, snapshot.context.settings.teams);
  return `${gone.name} is gone (${team}, ${label}). He was first in your plan.`;
}

/** A row this many points behind the best, or fewer, is never held back. */
const NEAR_BEST_POINTS = 5;

/** Whether a row waits under "Show more" (issue #2462): well behind the best and in no
 * hurry. By value and chance alone, the same at every position. A row whose gap or chance
 * isn't known stays. Which rows show first and nothing else: no number or order changes. */
export function waitsUnderMore(row: Pick<OptionRow, "behind" | "chance">): boolean {
  if (row.behind === null || row.chance === null) return false;
  return row.behind > NEAR_BEST_POINTS && Math.round(row.chance * 100) >= SURE_TO_LAST;
}

/** `waitsUnderMore` while the pick is still being worked out: the first order is from before
 * the whole-draft check, and may have a kicker or a defense second in round 2. */
export function waitsWhileWorking(row: Pick<OptionRow, "behind" | "chance" | "position">): boolean {
  const late = row.position === "K" || row.position === "DEF";
  return waitsUnderMore(row) || (late && (row.behind ?? 0) > NEAR_BEST_POINTS);
}

/** The options after the best one, as table rows (ranked from `from`). */
function otherRows(
  options: readonly Option[],
  from: number,
  chance: (option: Option) => number | null,
  nflTeams: ReadonlyMap<string, string>,
  openSlots: Parameters<typeof roleOf>[1],
  dynasty: Parameters<typeof dynastyLineFor>[0],
  news: DraftState["news"],
  injury: InjuryLookup,
): OptionRow[] {
  return options.map((option, index) => ({
    rank: index + from,
    injury: injury(option.playerId),
    playerId: option.playerId,
    name: option.name,
    position: option.position,
    nflTeam: optionTeam(option, nflTeams),
    behind: option.behindBest,
    chance: chance(option),
    role: roleOf(option, openSlots),
    findings: findingViews(option),
    news: newsView(news[option.playerId]),
    dynastyLine: dynastyLineFor(dynasty, option.playerId),
  }));
}

/** The card's label while the whole-draft check runs. */
export const WORKING = "Working out your pick…";
export const BEST_SO_FAR = "Best so far";

/** The advice card's title; while the connection is down it says how old the advice
 * is (counted from when the trouble began), since picks may have been made since. */
export function adviceTitle(
  onTheClock: boolean,
  mine: string | null,
  lostFor: number | null,
  yourTurn = false,
  pending: AdviceView["pending"] = null,
): string {
  const asOf = lostFor === null ? "" : `, as of ${agoWords(lostFor)}`;
  if (pending === "working") return WORKING;
  if (pending === "soFar") return BEST_SO_FAR;
  if (onTheClock && !yourTurn) {
    return lostFor === null ? "Best pick now" : `Best pick as of ${agoWords(lostFor)}`;
  }
  const base = yourTurn
    ? "Your pick"
    : mine === null
      ? "Plan for your next pick"
      : `Plan for ${mine}`;
  return `${base}${asOf}`;
}

/** The most the second option may trail the first (points a season, or of team value)
 * for the two to be called a toss-up. The same line the advice itself draws: see
 * `TOO_CLOSE` in backend/src/ontheclock/recommend/picks.py. */
export const TOSS_UP_POINTS = 1.0;

/** The same line for an answer from the whole-draft check, which plays the rest of the
 * draft a hundred times: its numbers carry some luck, so a lead this small can turn
 * round with other dice. The planner's own near ties use it too (`NEAR` in
 * backend/src/ontheclock/recommend/planner.py). */
export const TOSS_UP_PLANNED_POINTS = 3.0;

/** The toss-up line for this kind of answer. */
export function tossUpLine(planned: boolean): number {
  return planned ? TOSS_UP_PLANNED_POINTS : TOSS_UP_POINTS;
}

/** The most names a toss-up says. */
const TOSS_UP_NAMES = 2;

/** Every option after the first that is within the toss-up line of it. */
function levelWith(options: readonly Option[], planned: boolean): readonly Option[] {
  const line = tossUpLine(planned);
  return options
    .slice(1)
    .filter((option) => option.behindBest !== null && option.behindBest <= line);
}

/** The players the toss-up names. */
function namedInTossUp(options: readonly Option[], planned: boolean): readonly Option[] {
  return levelWith(options, planned).slice(0, planned ? TOSS_UP_NAMES : 1);
}

/** "Toss-up with NAME (0.9 points)" for a quick answer; for the whole-draft check's,
 * "Toss-up with NAME and NAME", with no number (it would say more than is known). Null
 * when the second option is further behind than the line (or there is none). */
export function tossUpWith(options: readonly Option[], planned: boolean): string | null {
  const second = options[1];
  const line = tossUpLine(planned);
  if (second === undefined || second.behindBest === null) return null;
  if (second.behindBest > line) return null;
  if (planned) {
    const names = namedInTossUp(options, planned).map((option) => option.name);
    return `Toss-up with ${names.join(" and ")}`;
  }
  const gap = points(second.behindBest);
  if (gap === "0") return `Toss-up with ${second.name}`;
  return `Toss-up with ${second.name} (${gap} ${gap === "1" ? "point" : "points"})`;
}

/** Where the advice is being read: the page's clock, and whether it is the person's
 * turn on the board now (the advice itself may be for an earlier board). */
interface AdviceMoment {
  readonly nowMs: number;
  readonly myTurn: boolean;
  /** The person's pick clock: which pick, and the seconds left on it (null when
   * unknown, or when it isn't their turn). */
  readonly turn: string | null;
  readonly secondsLeft: number | null;
}

function momentOf(clock: ClockView | null, nowMs: number): AdviceMoment {
  if (clock?.mode !== "mine") return { nowMs, myTurn: false, turn: null, secondsLeft: null };
  return { nowMs, myTurn: true, turn: clock.turn ?? null, secondsLeft: clock.secondsLeft };
}

const RATHER = "If you'd rather take someone else";

/** Every open starting spot is a defender's: that card leads. With a spot open for anyone
 * else, or at an auction, the best pick leads as ever. */
function defendersFirst(view: AdviceView): AdviceView {
  if (view.auction !== null) return view;
  const title = view.pending || view.connectionLost ? view.title : RATHER;
  return { ...view, title, defendersLead: true };
}

/** What a league that starts defenders adds to the advice: the one line that we don't
 * rate them and, late in the draft, the card that says to fill those spots. A league that
 * starts none gets its view back untouched. */
function withDefenders(
  view: AdviceView,
  snapshot: DraftSnapshot,
  managerId: string | null,
): AdviceView {
  const slots = snapshot.context.roster.slots as Readonly<Record<string, number | undefined>>;
  if (defenderSpotsIn(slots) === 0) return view;
  const notes = [IDP_PANEL_NOTE, ...view.notes];
  const team =
    managerId === null
      ? undefined
      : snapshot.teams.find((candidate) => candidate.managerId === managerId);
  if (view.status !== "ready" || team === undefined) return { ...view, notes };
  const open = defenderSpotsIn(team.openSlots);
  const picksLeft = team.rosterSpotsLeft;
  // The same count as the bar's "Need ...": the open starting spots, bench not counted.
  if (open === 0 || picksLeft === 0 || picksLeft > team.openStarters) return { ...view, notes };
  const spots = team.openStarters === 1 ? "1 spot open" : `${team.openStarters} spots open`;
  const left =
    view.auction !== null && team.budgetLeft !== null
      ? `$${team.budgetLeft} left`
      : picksLeft === 1
        ? "1 pick left"
        : `${picksLeft} picks left`;
  const filled = { ...view, notes, fillDefenders: `Fill your defenders now: ${spots}, ${left}` };
  return open < team.openStarters ? filled : defendersFirst(filled);
}

function adviceView(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
): AdviceView {
  return withDefenders(
    adviceViewFor(state, snapshot, managerId, nflTeams, moment),
    snapshot,
    managerId,
  );
}

function adviceViewFor(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
): AdviceView {
  if (managerId === null) return noAdvice("noTeam", CHOOSE_FOR_ADVICE);
  const served = state.advice;
  if (served === null || served.advice.managerId !== managerId) {
    const why = notHere(state.noAdvice, snapshot, "Working out your options…");
    return noAdvice(why.status, why.reason);
  }
  const sheet = served.advice.auction ?? null;
  // An auction's advice is the sheet (the server sends none for picks): none now is a fault.
  if (sheet === null && (isAuctionBoard(snapshot) || auctionUnreadable(served))) {
    return noAdvice("none", AUCTION_UNREADABLE);
  }
  if (sheet !== null)
    return auctionView(served, sheet, snapshot, nflTeams, {
      block: state.block,
      sleeperNow: moment.nowMs - aheadOfSleeper(state),
      myTurn: moment.myTurn,
    });
  const view = snakeAdvice(state, snapshot, served, nflTeams, moment);
  return withNextPicks(view, served, snapshot.context.settings.teams);
}

/** What follows the best pick: between turns (with odds, in a draft that is not a
 * dynasty one) the short list and the table after it, else the plain table. */
function listParts(
  state: DraftState,
  snapshot: DraftSnapshot,
  served: ServedAdvice,
  rows: readonly OptionRow[],
  betweenTurns: boolean,
): Pick<AdviceView, "others" | "listed" | "plan" | "gone" | "goneName"> {
  const ordinary = (served.dynasty ?? null) === null && served.noOddsBecause === null;
  const found =
    betweenTurns && ordinary ? planView(rows, wholeDraftCheckRuns(snapshot.context)) : null;
  if (found === null) {
    return { others: rows.slice(1), listed: rows, plan: null, gone: null, goneName: null };
  }
  const gone = goneLine(state.gone, snapshot, served.advice.managerId);
  const goneName = gone === null ? null : (state.gone?.name ?? null);
  return { others: found.rest, listed: rows, plan: found.plan, gone, goneName };
}

/** Whether there are chances to show: something was predicted, and on the clock some
 * option has one for the following pick. Off the clock `stays` can be missing (the last
 * pick) while `pHere` still stands. */
function oddsToShow(served: ServedAdvice, options: readonly Option[]): boolean {
  if (served.noOddsBecause !== null) return false;
  return !served.advice.onTheClock || options.some((option) => option.stays !== null);
}

/** Which chance the list shows: none for odds worked out for an earlier board; on the
 * clock the chance to last to the following pick, else to be there at the person's.
 * None either when nothing was predicted: `pHere` is then 1 for everyone (#1576). */
function chanceFor(
  yourTurn: boolean,
  onTheClock: boolean,
  hasOdds: boolean,
): (option: Option) => number | null {
  if (yourTurn || !hasOdds) return () => null;
  if (onTheClock) return (option) => option.stays;
  return (option) => option.pHere;
}

/** No option to show: emptied only by the picks since (new advice is on its way), or
 * there never was one. */
function noOptionsLeft(draft: ServedAdvice["advice"], notes: readonly string[]): AdviceView {
  if (draft.advice.options.length > 0) return noAdvice("pending", CATCHING_UP, notes);
  const reason =
    draft.pickNo === null ? "You have no picks left." : "No players left to choose from.";
  return noAdvice("none", reason, notes);
}

/** The server's whole-draft check is running for the answer on the clock. */
function isChecking(served: ServedAdvice, current: boolean): boolean {
  return current && served.advice.onTheClock && planIsPending(served);
}

/** The longest a person on the clock is left with an unfinished answer (ms), and the
 * seconds on the pick clock at which whatever there is is shown as the answer. */
export const UNFINISHED_MS = 4000;
export const UNFINISHED_UNTIL_SECONDS = 15;

/** How sure the card on the person's turn is. A lost connection says how old the answer
 * is instead. */
function pendingFor(
  state: DraftState,
  moment: AdviceMoment,
  lostFor: number | null,
  unsure: boolean,
): AdviceView["pending"] {
  if (!unsure || lostFor !== null) return null;
  return waitedTooLong(state, moment) ? "soFar" : "working";
}

function waitedTooLong(state: DraftState, moment: AdviceMoment): boolean {
  if (moment.secondsLeft !== null && moment.secondsLeft <= UNFINISHED_UNTIL_SECONDS) return true;
  const since = state.turnSince;
  return (
    since !== null &&
    moment.turn === `pick-${since.pickNo}` &&
    moment.nowMs - since.at >= UNFINISHED_MS
  );
}

/** The reasons with what he adds, where the band doesn't say it. Between level players
 * (`leads`) it is the first thing to know, and a phone shows only one. */
function withAdded(reasons: string[], added: string | null, leads: boolean): string[] {
  if (added === null) return reasons;
  return leads ? [added, ...reasons] : [...reasons, added];
}

/** What `cardWords` needs besides the advice and its options. */
interface CardMoment {
  /** The whole-draft check runs in this kind of draft. */
  readonly checkRuns: boolean;
  readonly fresh: boolean;
  readonly yourTurn: boolean;
  readonly hasOdds: boolean;
  readonly waiting: Waiting;
  readonly mine: string | null;
  /** Open starting spots the best pick leaves open (see `openSpots`), or null. */
  readonly open: OpenSpots | null;
  /** The slots "My team" shows as open; null when the team is not there. */
  readonly teamOpen: TeamOpen | null;
  /** The best pick is a kicker, defense or second quarterback before its time. */
  readonly early: EarlyPick | null;
}

/** See `earlyPick`: the picks left and open spots as `openSpotsFor` counts them. Only
 * on a final whole-draft answer for this turn (`final`): a heading that comes and goes is
 * worse than none. */
function earlyFor(
  snapshot: DraftSnapshot,
  served: ServedAdvice,
  best: Option,
  final: boolean,
): EarlyPick | null {
  const { managerId, advice, onTheClock } = served.advice;
  if (!final || !onTheClock || advice.orderedBy !== "planner" || served.dynasty) return null;
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  if (team === undefined || !saysEarly(snapshot.context)) return null;
  const slots = snapshot.context.roster.slots as Record<string, number>;
  const size = Object.values(slots).reduce((sum, n) => sum + n, 0);
  return earlyPick(best, openNow(snapshot, team), size - team.entries.length, slots);
}

/** A level player at a position nobody waits on, for an early pick's reasons; null when
 * the reason about open spots names him already. */
function asGoodAs(
  options: readonly Option[],
  level: readonly string[],
  open: OpenSpots | null,
): Option | null {
  const other = options.find(
    (option) =>
      level.includes(option.playerId) && ["RB", "WR", "TE"].includes(option.position ?? ""),
  );
  return other === undefined || other.name === open?.rival?.name ? null : other;
}

/** The words of an early pick: its heading, and the sentence about a level player at
 * another position. With one level and the early pick likely to last (`oddsShown`: the
 * card says his chance), he can wait, and the heading says so. */
function earlyWords(
  early: EarlyPick,
  best: Option,
  other: Option | null,
  oddsShown: boolean,
): { readonly heading: string; readonly asGood: string | null; readonly waits: boolean } {
  if (other === null) return { heading: EARLY_HEADINGS[early], asGood: null, waits: false };
  const shown = (option: Option) => Math.round((option.stays ?? 0) * 100);
  const asGood = `${other.name} is as good a pick`;
  const waits = oddsShown && best.stays !== null && shown(best) >= LIKELY_TO_LAST;
  if (!waits) return { heading: EARLY_HEADINGS[early], asGood: `${asGood}.`, waits };
  const sooner = other.stays !== null && shown(other) <= shown(best) - LIKELIER_GONE_BY;
  return {
    heading: WAIT_HEADINGS[early],
    asGood: sooner ? `${asGood}, and likelier to be gone.` : `${asGood}.`,
    waits,
  };
}

/** The open starting spots the best pick leaves open, from the board's own count of the
 * team's spots and picks (see `openSpots`); null when the team is not there to count. */
function openSpotsFor(
  snapshot: DraftSnapshot,
  managerId: string,
  best: Option,
  options: readonly Option[],
  planned: boolean,
): OpenSpots | null {
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  if (team === undefined) return null;
  const size = Object.values(snapshot.context.roster.slots as Record<string, number>).reduce(
    (sum, n) => sum + n,
    0,
  );
  return openSpots(best, options, openNow(snapshot, team), size - team.entries.length, planned);
}

function teamOpenOf(snapshot: DraftSnapshot, managerId: string): TeamOpen | null {
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  return team === undefined ? null : openNow(snapshot, team);
}

/** The pick that the chance to last is about, on the clock. */
interface Waiting {
  /** "3.12"; null when no pick can be named. */
  readonly label: string | null;
  /** The server says it is the pick after two in a row. */
  readonly pair: boolean;
  /** Two in a row, from a server that doesn't say which pick its chances are about. */
  readonly nextTurn: boolean;
}

/** The following pick, except at the first of two back-to-back picks: the chances are
 * then about the pick after both, which the server names. */
function waitingFor(draft: ServedAdvice["advice"], teams: number): Waiting {
  const following = draft.followingPickNo;
  const named = following === null ? null : pickLabel(following, teams);
  const plain = { label: named, pair: false, nextTurn: false };
  // An older server has no such field at all.
  const waiting = draft.waitingPickNo as number | null | undefined;
  if (waiting === undefined) {
    const next = draft.pickNo !== null && following === draft.pickNo + 1;
    return next ? { label: null, pair: false, nextTurn: true } : plain;
  }
  if (waiting === null || following === null || waiting <= following) return plain;
  return { label: pickLabel(waiting, teams), pair: true, nextTurn: false };
}

/** What a kicker, defense or second quarterback suggested early needs said; nothing for
 * any other best pick. */
function earlyOn(
  at: CardMoment,
  options: readonly Option[],
  level: readonly string[],
): { readonly heading: string | null; readonly asGood: string | null; readonly waits: boolean } {
  if (at.early === null) return { heading: null, asGood: null, waits: false };
  const other = asGoodAs(options, level, at.open);
  return earlyWords(at.early, options[0] as Option, other, at.hasOdds);
}

/** `leads`: between level players what he adds is the first thing to know, and a phone
 * shows only one. */
function withAdded(reasons: string[], added: string | null, leads: boolean): string[] {
  if (added === null) return reasons;
  return leads ? [added, ...reasons] : [...reasons, added];
}

/** The toss-up badge and the reasons of the best-pick card. On the person's turn with
 * advice for an earlier board only the reason about the slot is given, since "x% to be
 * there" would be about another pick. */
function cardWords(
  served: ServedAdvice,
  options: readonly Option[],
  at: CardMoment,
): {
  tossUp: string | null;
  band: LeadBand | null;
  level: readonly string[];
  reasons: string[];
  early: string | null;
} {
  const draft = served.advice;
  const first = options[0] as Option;
  const planned = draft.advice.orderedBy === "planner";
  const onTheClock = draft.onTheClock;
  const tossUp =
    onTheClock && at.fresh && (served.dynasty ?? null) === null
      ? tossUpWith(options, planned)
      : null;
  const rookie = served.dynasty?.kind === "rookie";
  const { band, level } = cardBand(options, served, at, tossUp);
  if (at.yourTurn) {
    const role = rookie ? null : roleReason(first, draft.advice.openSlots, at.teamOpen, true);
    return { tossUp, band, level, reasons: role === null ? [] : [role], early: null };
  }
  const early = earlyOn(at, options, level);
  const reasons = reasonsFor(
    first,
    options[1],
    onTheClock,
    at.hasOdds ? at.waiting.label : null,
    at.mine,
    draft.advice.openSlots,
    planned,
    {
      rest: options.slice(1, 5),
      tossUp: tossUp !== null,
      // The tiles say each one's chance, where there is one to say.
      tilesShown: band?.kind === "toss",
      waits: early.waits,
      leadShown: band?.kind === "lead",
      roleShown: true,
      open: at.open,
      pair: at.waiting.pair,
      nextTurn: at.waiting.nextTurn,
      teamOpen: at.teamOpen,
      unpredicted: served.noOddsBecause !== null,
      rookie,
      asGood: early.asGood,
    },
  );
  const added = early.waits ? null : addsReason(first, band, served, at.fresh);
  const all = withAdded(reasons, added, band?.kind === "toss" && at.open === null);
  return { tossUp, band, level, reasons: all, early: early.heading };
}

const AT_POSITION: Readonly<Record<string, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "wide receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

/** The band and who is level with the best. */
function cardBand(
  options: readonly Option[],
  served: ServedAdvice,
  at: CardMoment,
  tossUp: string | null,
): { band: LeadBand | null; level: readonly string[] } {
  const planned = served.advice.advice.orderedBy === "planner";
  const final = served.advice.onTheClock && at.fresh && planned;
  return {
    band: bandFor(options, served, { ordered: planned || at.checkRuns, final, tossUp }),
    level: levelWith(options, planned).map((option) => option.playerId),
  };
}

/** What he adds in words, where the band doesn't say it: on the clock with fresh advice,
 * outside rookie drafts, and only where he adds anything. */
function addsReason(
  best: Option,
  band: LeadBand | null,
  served: ServedAdvice,
  fresh: boolean,
): string | null {
  const elsewhere = band?.kind === "value" || served.dynasty?.kind === "rookie";
  if (elsewhere || !fresh || !served.advice.onTheClock || !(best.teamValue >= 0.05)) return null;
  const added = points(best.teamValue);
  const at = AT_POSITION[best.position ?? ""] ?? "that position";
  const word = added === "1" ? "point" : "points";
  return `Adds ${added} ${word} to your team against what you'd expect to get at ${at} later.`;
}

/** The band: what he adds where the order isn't the whole-draft check's; where it is,
 * the lead over the next player or the toss-up, and nothing until that answer is final. */
function bandFor(
  options: readonly Option[],
  served: ServedAdvice,
  at: { readonly ordered: boolean; readonly final: boolean; readonly tossUp: string | null },
): LeadBand | null {
  const [first, second] = options;
  if (first === undefined) return null;
  if (!at.ordered) {
    const words = (served.dynasty ?? null) === null ? "points added" : "team value";
    return { kind: "value", big: signedPoints(first.teamValue, "\u2212"), words, small: null };
  }
  if (!at.final || second === undefined || second.behindBest === null) return null;
  if (at.tossUp !== null) {
    return { kind: "toss", big: "Toss-up", words: at.tossUp.replace(/^Toss-up /, ""), small: null };
  }
  if (second.behindBest <= tossUpLine(true)) return null;
  return {
    kind: "lead",
    big: String(Math.round(second.behindBest)),
    words: `better than ${second.name}`,
    small: "points over the season",
  };
}

/** The answer on the clock is for the pick the person has just made (the board shows
 * it, new advice is on its way): say what was taken, calmly, not "Best pick now" in the
 * on-the-clock look for a pick that is over. */
function justPicked(
  snapshot: DraftSnapshot,
  draft: ServedAdvice["advice"],
  myTurn: boolean,
): AdviceView | null {
  // Two picks in a row: the person is on the clock again and needs the options now.
  if (myTurn || !draft.onTheClock || draft.pickNo === null) return null;
  const made = snapshot.picks.find(
    (pick) =>
      pick.pickNo === draft.pickNo && pick.manager.platformId === draft.managerId && !pick.isKeeper,
  );
  if (made === undefined) return null;
  const name = made.player.name.trim();
  const took = name === "" ? "Pick made." : `You took ${name}.`;
  // After the last pick there is nothing left to plan.
  return noAdvice("pending", tookWords(took, draft.followingPickNo === null));
}

/** `cut`: no new plan can come, so none is promised. */
const tookWords = (took: string, last: boolean, cut = false): string => {
  if (last) return `${took} That was your last pick.`;
  return cut ? took : `${took} Planning your next pick…`;
};

/** How long the card of a pick just made stays at least (ms). */
export const LANDED_MS = 2500;

/** The person's next pick; null when there is none left. */
function nextOwnPick(snapshot: DraftSnapshot, managerId: string): number | null {
  if (snapshot.status === "complete") return null;
  return turnOf(snapshot, managerId)?.nextPickNo ?? null;
}

/** "Your RB1": his place among the team's players at his position, in the order drafted. */
function rosterRole(
  own: readonly DraftPick[],
  made: DraftPick,
  position: Position | null,
): string | null {
  if (position === null) return null;
  const earlier = own.filter(
    (pick) => pick.player.position === position && pick.pickNo < made.pickNo,
  );
  return `Your ${position}${earlier.length + 1}`;
}

/** The person's picks, in the order made; none in an auction, whose clock says it. */
function ownPicks(snapshot: DraftSnapshot, managerId: string): DraftPick[] {
  if (snapshot.context.settings.draftType === "auction") return [];
  return snapshot.picks
    .filter((pick) => pick.manager.platformId === managerId)
    .sort((a, b) => a.pickNo - b.pickNo);
}

/** Whether a pick is one the card is still for: heard as it was made, and either the last,
 * or not yet `LANDED_MS` old, or with no plan for the next one yet. */
function stillNews(
  state: DraftState,
  made: DraftPick,
  nowMs: number,
  at: { readonly last: boolean; readonly status: AdviceView["status"] },
): boolean {
  const heard = state.pickHeard[made.pickNo];
  if (heard === undefined) return false;
  if (at.last || nowMs - heard < LANDED_MS) return true;
  const served = state.advice?.advice;
  const planned =
    served?.managerId === made.manager.platformId && (served.pickNo ?? 0) > made.pickNo;
  // No plan and none coming (the server says why): the reason shows instead.
  return !planned && at.status !== "none";
}

/** Whether no new plan can come: our own connection is lost, or the draft's feed has stopped. */
const cutOff = (state: DraftState): boolean =>
  state.troubleSince !== null || state.live?.feed === "stopped";

/** The person's newest pick, while it is news: heard under `LANDED_MS` ago, or with no
 * plan for the next one yet. After the last pick it stays. Never while they are on the
 * clock (two picks in a row), and an auction's clock says it already. */
function landedView(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
  status: AdviceView["status"],
): LandedView | null {
  if (managerId === null || moment.myTurn) return null;
  const own = ownPicks(snapshot, managerId);
  const made = own.filter((pick) => !pick.isKeeper).at(-1);
  if (made === undefined) return null;
  const name = made.player.name.trim();
  const after = nextOwnPick(snapshot, managerId);
  const last = after === null;
  if (name === "" || !stillNews(state, made, moment.nowMs, { last, status })) return null;
  const teams = snapshot.context.settings.teams;
  const ids = pickIds(made);
  const option = state.advice?.advice.advice.options.find((o) => ids.includes(o.playerId));
  const playerId = option?.playerId ?? ids.at(-1) ?? made.player.playerKey;
  const position = made.player.position ?? option?.position ?? null;
  return {
    playerId,
    name,
    position,
    nflTeam: teamOf(nflTeams, playerId, made.player.nflTeam),
    pick: pickLabel(made.pickNo, teams),
    overall: `${ordinal(made.pickNo)} overall`,
    role: rosterRole(own, made, position),
    next: after === null ? null : pickLabel(after, teams),
    spoken: tookWords(`You took ${name}.`, last, cutOff(state)),
  };
}

function snakeAdvice(
  state: DraftState,
  snapshot: DraftSnapshot,
  served: ServedAdvice,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
): AdviceView {
  const took = justPicked(snapshot, served.advice, moment.myTurn);
  if (took !== null) return took;
  const teams = snapshot.context.settings.teams;
  const draft = served.advice;
  const fresh = draft.engineVersion === snapshot.version;
  const options = rebased(stillOpen(draft.advice.options, fresh, takenPlayers(snapshot)));
  const onTheClock = draft.onTheClock;
  const mine = draft.pickNo === null ? null : pickLabel(draft.pickNo, teams);
  const waiting = waitingFor(draft, teams);
  const hasOdds = oddsToShow(served, options);
  const notes = adviceNotes(served);
  const first = options[0];
  if (first === undefined) return noOptionsLeft(draft, notes);
  // Odds worked out for an earlier board say nothing about the pick that is now.
  const yourTurn = moment.myTurn && !fresh;
  const chance = chanceFor(yourTurn, onTheClock, hasOdds);
  const injury = injuryLookup(served);
  const lostFor = secondsSince(state.troubleSince, moment.nowMs);
  // It is the person's turn, but these options were worked out for an earlier board:
  // "x% to be there at your pick" would be about the pick that is now.
  // Only a server that says so is waiting for a check; an older one never does.
  const checking = isChecking(served, fresh && !yourTurn);
  const pending = pendingFor(state, moment, lostFor, yourTurn || checking);
  const words = cardWords(served, options, {
    checkRuns: wholeDraftCheckRuns(snapshot.context),
    fresh,
    yourTurn,
    hasOdds,
    waiting,
    mine,
    // Nothing is said about slots in a rookie draft.
    open:
      checking || !fresh || !onTheClock || rookieDraft(snapshot.context)
        ? null
        : openSpotsFor(
            snapshot,
            draft.managerId,
            first,
            options,
            draft.advice.orderedBy === "planner",
          ),
    teamOpen: teamOpenOf(snapshot, draft.managerId),
    early: earlyFor(snapshot, served, first, fresh && !checking),
  });
  // Between turns with odds in an ordinary draft: the short list stands in for the card
  // (on your turn with old advice there are no odds, so no list).
  const betweenTurns = !onTheClock && mine !== null;
  const rows = otherRows(
    options,
    1,
    chance,
    nflTeams,
    draft.advice.openSlots,
    served.dynasty,
    state.news,
    injury,
  );
  const best = bestPick(first, served, injury, state.news[first.playerId], nflTeams, {
    openSlots: draft.advice.openSlots,
    ...words,
  });
  return {
    status: "ready",
    reason: null,
    fresh,
    title: adviceTitle(onTheClock, mine, lostFor, yourTurn, pending),
    connectionLost: lostFor !== null,
    best,
    ...listParts(state, snapshot, served, rows, betweenTurns),
    fillDefenders: null,
    checking,
    pending,
    turn: moment.turn,
    landed: null,
    oddsLabel: yourTurn ? null : oddsLabelFor(onTheClock, hasOdds, mine, waiting),
    notes,
    auction: null,
    dynasty: dynastyBanner(served.dynasty),
  };
}

// ------------------------------------------------------------------ who lasts

/** The pick the odds' second column is about, and each player's chance to be there.
 * With two picks in a row (no other team picks between) "the following pick" is a minute
 * after the next one and everyone is still there, so it is the pick after both (#3073);
 * with none after them there is nothing to say. An older answer has no `afterPickNo`. */
function secondTurn(report: AvailabilityReport): {
  readonly pickNo: number | null;
  readonly chance: (player: AvailabilityReport["players"][number]) => number | null;
} {
  const inARow =
    report.followingPickNo !== null && report.picksBeforeFollowing === report.picksBeforeNext;
  if (!inARow || (report as { afterPickNo?: number | null }).afterPickNo === undefined) {
    return { pickNo: report.followingPickNo, chance: (player) => player.pFollowing };
  }
  const pickNo = report.afterPickNo;
  return { pickNo, chance: (player) => (pickNo === null ? null : (player.pAfter ?? null)) };
}

/** The advice's table of what waiting costs, when it is for this team and this turn. */
function waitsFor(
  served: DraftState["advice"],
  managerId: string,
  pickNo: number | null,
): readonly PositionWait[] | null {
  const advice = served?.advice;
  if (advice === undefined || advice.managerId !== managerId || advice.pickNo !== pickNo) {
    return null;
  }
  return advice.waiting ?? null;
}

/** Odds with nothing in them, and why. */
function noOdds(status: Exclude<OddsView["status"], "ready">, reason: string): OddsView {
  return {
    status,
    reason,
    fresh: true,
    showNext: true,
    nextLabel: null,
    followingLabel: null,
    rows: [],
    notes: [],
  };
}

function oddsView(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
): OddsView {
  if (managerId === null) return noOdds("noTeam", CHOOSE_FOR_ODDS);
  const report = state.report;
  if (report === null || report.managerId !== managerId) {
    const why = notHere(state.noReport, snapshot, "Working out the picks before yours…");
    return noOdds(why.status, why.reason);
  }
  const teams = snapshot.context.settings.teams;
  const notes = [...(report.history?.notes ?? [])];
  if (report.unknownPlayersDrafted > 0) {
    const n = report.unknownPlayersDrafted;
    notes.push(
      n === 1 ? "1 drafted player isn't on our list." : `${n} drafted players aren't on our list.`,
    );
  }
  // Older servers don't send the flag.
  if ((report as { marksWaiting?: boolean }).marksWaiting === true) {
    notes.push("Your autopick marks are waiting: these odds don't have them yet.");
  }
  const fresh = report.engineVersion === snapshot.version;
  const players = withoutTaken(report.players, fresh, takenPlayers(snapshot));
  // The statuses come with the advice: the report only has the odds.
  const injury = injuryLookup(state.advice);
  const second = secondTurn(report);
  const waiting = waitsFor(state.advice, managerId, report.nextPickNo);
  return {
    status: "ready",
    reason: null,
    fresh,
    showNext: !report.onTheClock,
    ...(waiting === null ? {} : { waiting }),
    nextLabel: report.nextPickNo === null ? null : pickLabel(report.nextPickNo, teams),
    followingLabel: second.pickNo === null ? null : pickLabel(second.pickNo, teams),
    rows: players.map((player) => ({
      playerId: player.playerId,
      injury: injury(player.playerId),
      name: player.name,
      position: player.position,
      nflTeam: teamOf(nflTeams, player.playerId, player.nflTeam),
      adp: player.adp > 0 ? player.adp : null,
      next: player.pNext,
      following: second.chance(player),
    })),
    ...(report.picksFrom === undefined ? {} : { picksFrom: report.picksFrom }),
    notes,
  };
}

// ------------------------------------------------------------------ opponents

/** A player's NFL team: the projections' (through the advice) or a pick's first, as
 * the fresher, else the one the report gave. Reports name players by the platform's
 * id, the advice and the picks by our key. */
function teamOf(
  nflTeams: ReadonlyMap<string, string>,
  playerId: string,
  reported: string | null | undefined,
): string | null {
  return nflTeams.get(`sleeper:${playerId}`) ?? nflTeams.get(playerId) ?? reported ?? null;
}

function likelyViews(
  likely: readonly {
    readonly playerId: string;
    readonly name: string;
    readonly position: Position | null;
    readonly nflTeam?: string | null;
    readonly probability: number;
  }[],
  nflTeams: ReadonlyMap<string, string>,
): LikelyView[] {
  return likely.slice(0, 3).map((one) => ({
    playerId: one.playerId,
    name: one.name,
    position: one.position,
    nflTeam: teamOf(nflTeams, one.playerId, one.nflTeam),
    chance: one.probability,
  }));
}

function upcomingViews(
  snapshot: DraftSnapshot,
  report: AvailabilityReport,
  nflTeams: ReadonlyMap<string, string>,
): UpcomingView[] {
  const teams = snapshot.context.settings.teams;
  const names = managers(snapshot);
  // A server from before this list existed sends none.
  const upcoming = (report.upcomingPicks as AvailabilityReport["upcomingPicks"] | undefined) ?? [];
  return upcoming.map((pick) => ({
    pickNo: pick.pickNo,
    pick: pickLabel(pick.pickNo, teams),
    team: managerName(names.get(pick.managerId), pick.teamSlot),
    managerId: pick.managerId,
    onTheClock: snapshot.onTheClock?.pickNo === pick.pickNo,
    likely: likelyViews(pick.likely, nflTeams),
  }));
}

/** The person's next pick that is not already here, which "before me" is measured
 * against: on the clock, that is the pick after this one. */
function myNextPickNo(
  snapshot: DraftSnapshot,
  managerId: string | null,
  followingPickNo: number | null,
): number | null {
  const mine = managerId === null ? undefined : turnOf(snapshot, managerId);
  const mineNow = mine !== undefined && mine.nextPickNo === snapshot.onTheClock?.pickNo;
  return mineNow ? followingPickNo : (mine?.nextPickNo ?? null);
}

/** On the person's turn the report lists the picks that follow it: whether they follow
 * this one turn or two in a row (the list then starts after the second). */
function followingTurns(
  snapshot: DraftSnapshot,
  report: AvailabilityReport,
  managerId: string | null,
): OpponentsView["onMyTurn"] {
  const first = (report.upcomingPicks as AvailabilityReport["upcomingPicks"] | undefined)?.[0];
  if (first === undefined || snapshot.onTheClock?.managerId !== managerId) return undefined;
  const following = report.followingPickNo;
  return following !== null && first.pickNo > following ? "twice" : "once";
}

/** The pick "before me" is measured against while the person is on the clock: the one
 * after this turn, or after two in a row the one after both. */
function measuredAgainst(
  onMyTurn: OpponentsView["onMyTurn"],
  report: AvailabilityReport | null,
  followingPickNo: number | null,
): number | null {
  return onMyTurn === "twice" ? (report?.afterPickNo ?? null) : followingPickNo;
}

/** What the person has said, and is saying, about who makes the teams' picks. */
interface Words {
  /** Who is up for bids, for what the other teams can still do about it. */
  readonly up: AuctionBlock | null;
  readonly said: Readonly<Record<number, Presence>> | null;
  readonly saying: number | null;
  readonly sayProblem: string | null;
}

function opponentsView(
  snapshot: DraftSnapshot,
  report: AvailabilityReport | null,
  managerId: string | null,
  followingPickNo: number | null,
  nflTeams: ReadonlyMap<string, string>,
  words: Words,
): OpponentsView {
  const fresh = report !== null && report.engineVersion === snapshot.version;
  const mineReport = fresh && report !== null && report.managerId === managerId;
  const upcoming = mineReport ? upcomingViews(snapshot, report, nflTeams) : [];
  // The list of picks before the person's turn has the pick on the clock too: once there.
  const likelyNow = (): LikelyView[] =>
    fresh && report !== null && upcoming.length === 0
      ? likelyViews(report.currentPickLikely, nflTeams)
      : [];
  const onMyTurn = mineReport ? followingTurns(snapshot, report, managerId) : undefined;
  const measured = measuredAgainst(onMyTurn, report, followingPickNo);
  const myNext = myNextPickNo(snapshot, managerId, measured);
  const outlook = new Map((report?.opponents ?? []).map((o) => [o.managerId, o]));
  const habits = new Map(
    (report?.history?.managers ?? []).map((m) => [m.managerId, m.habits ?? []]),
  );
  const settings = snapshot.context.settings;
  return {
    rows: opponentRows(snapshot, outlook, managerId, myNext, likelyNow, words).map((row) => ({
      ...row,
      habits: (habits.get(row.managerId) ?? []).slice(0, 3),
    })),
    upcoming,
    onMyTurn,
    note: opponentsNote(snapshot, report),
    canSay: settings.draftType !== "auction" && snapshot.status !== "complete",
    sayProblem: words.sayProblem,
    notStarted: snapshot.status === "pre_draft" && onMyTurn === undefined,
  };
}

/** The word on a team: the server's last answer to the person, once there is one
 * (it lists every team said about), else what the latest report was worked out with. */
function presenceOf(
  slot: number | null,
  outlook: OpponentOutlook | undefined,
  said: Words["said"],
): Presence {
  if (said !== null) return (slot === null ? undefined : said[slot]) ?? "auto";
  return outlook?.presence ?? "auto";
}

function opponentsNote(snapshot: DraftSnapshot, report: AvailabilityReport | null): string | null {
  if (report !== null) return null;
  return snapshot.context.settings.draftType === "auction"
    ? "An auction has no pick order, so there are no likely picks."
    : "Likely picks appear once the predictions are in.";
}

/** The other teams, in the order they pick next (teams with no pick left last). */
function opponentRows(
  snapshot: DraftSnapshot,
  outlook: ReadonlyMap<string, OpponentOutlook>,
  managerId: string | null,
  myNext: number | null,
  likelyNow: () => LikelyView[],
  words: Words,
): OpponentRow[] {
  const teams = snapshot.context.settings.teams;
  const names = managers(snapshot);
  const slots = slotsByManager(snapshot.context);
  const rows: (OpponentRow & { readonly order: number })[] = [];
  for (const turn of snapshot.turns) {
    if (turn.managerId === managerId) continue;
    const upNow = snapshot.onTheClock?.managerId === turn.managerId;
    // Nobody is on the clock the day before the draft (#1490).
    const onTheClock = upNow && snapshot.status !== "pre_draft";
    const team = snapshot.teams.find((one) => one.managerId === turn.managerId);
    const slot = slots.get(turn.managerId) ?? null;
    const counts = rosterCounts(team);
    const money = teamMoney(snapshot, team, slot, words.up);
    rows.push({
      managerId: turn.managerId,
      name: managerName(names.get(turn.managerId), slot),
      onTheClock,
      nextPick: turn.nextPickNo === null ? null : pickLabel(turn.nextPickNo, teams),
      beforeMe: turn.nextPickNo !== null && myNext !== null && turn.nextPickNo < myNext,
      roster: rosterSummary(counts),
      counts,
      autopick: outlook.get(turn.managerId)?.autopickProbability ?? null,
      budget: money === null ? null : moneyWords(money),
      money,
      slot,
      presence: presenceOf(slot, outlook.get(turn.managerId), words.said),
      saying: slot !== null && words.saying === slot,
      likely: upNow ? likelyNow() : [],
      habits: [],
      order: turn.nextPickNo ?? Number.MAX_SAFE_INTEGER,
    });
  }
  rows.sort((a, b) => a.order - b.order);
  return rows.map(({ order: _order, ...row }) => row);
}

// ------------------------------------------------------------------ the panel

/** NFL teams by our player key, from the picks and from the advice (whose teams
 * come from the projections, the freshest source). The reports' own teams come from
 * the pick model's ADP table and are used only when neither knows the player. */
function knownNflTeams(snapshot: DraftSnapshot, advice: ServedAdvice | null): Map<string, string> {
  const out = new Map<string, string>();
  for (const pick of snapshot.picks) {
    if (pick.player.nflTeam !== null) out.set(pick.player.playerKey, pick.player.nflTeam);
  }
  for (const option of advice?.advice.advice.options ?? []) {
    const team = option.nflTeam as string | null | undefined;
    if (team !== null && team !== undefined) out.set(option.playerId, team);
  }
  return out;
}

/** The panel before the first board: only the connection, and what to wait for. */
function boardless(connection: ConnectionView, slot: number | null): PanelView {
  const status = slot === null ? "noTeam" : "pending";
  return {
    connection,
    hasBoard: false,
    yourTeam: null,
    boardBehind: false,
    league: null,
    teams: [],
    me: null,
    slotProblem: null,
    clock: null,
    advice: noAdvice(status, slot === null ? CHOOSE_FOR_ADVICE : WAITING_FOR_BOARD),
    odds: noOdds(status, slot === null ? CHOOSE_FOR_ODDS : WAITING_FOR_BOARD),
    hasOdds: true,
    opponents: { rows: [], upcoming: [], note: null, canSay: false, sayProblem: null },
    notices: [],
    report: null,
    keepers: null,
    byHand: null,
    finder: { taken: [], takenIds: new Set(), mineKey: null },
  };
}

const isAuctionBoard = (snapshot: DraftSnapshot): boolean =>
  snapshot.context.settings.draftType === "auction";

/** In an auction the warnings say "bid", since nobody there makes a pick in turn. */
function bidWords(connection: ConnectionView, snapshot: DraftSnapshot | null): ConnectionView {
  if (snapshot === null || !isAuctionBoard(snapshot)) return connection;
  const bid = (text: string) => text.replace("before you pick", "before you bid");
  const { detail, alert } = connection;
  return {
    ...connection,
    detail: detail === null ? null : bid(detail),
    ...(alert === undefined ? {} : { alert: bid(alert) }),
  };
}

/** What the person should know about the board itself: that it may be behind.
 * (An auction's lack of pick odds needs no notice: it has no "who lasts" tab, and the
 * notice cost a phone a third of its screen on every tab.) */
function boardNotices(live: LiveMessage): string[] {
  const snapshot = live.snapshot;
  const notices: string[] = [];
  if (live.feed === "stopped") {
    const why = live.feedError ? `: ${live.feedError}` : "";
    notices.push(`We lost track of this draft${why}. This is the last board we saw.`);
  } else if (snapshot.stale) {
    const auction = isAuctionBoard(snapshot);
    notices.push(
      snapshot.context.platform === "espn"
        ? `Handcuff isn't hearing everything from ESPN's draft room, so this board may be behind. Check ESPN's own board before you ${auction ? "bid" : "pick"}.`
        : `Sleeper can't be reached right now. This board may be a few ${auction ? "sales" : "picks"} behind.`,
    );
  }
  if (mostlyUnmatched(snapshot)) {
    notices.push(
      "We couldn't match some drafted players. Check that a suggestion is still available.",
    );
  }
  return notices;
}

/** More than one in ten drafted players on an ESPN board has no match (`espn:<id>`), so
 * the advice may not know he is gone. */
function mostlyUnmatched(snapshot: DraftSnapshot): boolean {
  if (snapshot.context.platform !== "espn") return false;
  const unmatched = snapshot.picks.filter((pick) => pick.player.playerKey.startsWith("espn:"));
  return unmatched.length * 10 > snapshot.picks.length;
}

/** The person's pick after the next one, from the report or else the advice, when
 * either is for their team. */
function myFollowingPickNo(state: DraftState, managerId: string | null): number | null {
  const mine = <T extends { readonly managerId: string }>(of: T | null | undefined): T | null =>
    of !== null && of !== undefined && of.managerId === managerId ? of : null;
  return mine(state.report)?.followingPickNo ?? mine(state.advice?.advice)?.followingPickNo ?? null;
}

/** Why there is no team to choose: the platform hasn't given the teams their places
 * on the board yet (Sleeper can leave a draft's order unset until it starts). */
function noOrderYet(snapshot: DraftSnapshot): string {
  const platform = snapshot.context.platform === "espn" ? "ESPN" : "Sleeper";
  return `${platform} hasn't set the draft order yet, so there is no team to choose. Your team list shows up here as soon as it does.`;
}

/** A rookie draft's advice with no role words: where a pick would sit on the team isn't
 * known, since only this draft's picks are. */
function withoutRoles(advice: AdviceView): AdviceView {
  const bare = (rows: readonly OptionRow[]): OptionRow[] =>
    rows.map((row) => ({ ...row, role: "" }));
  return {
    ...advice,
    best: advice.best === null ? null : { ...advice.best, role: "" },
    others: bare(advice.others),
    listed: bare(advice.listed),
  };
}

/** The advice and the odds, or, with no team to choose yet, why there are none. */
function answers(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  hasTeams: boolean,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
): Pick<PanelView, "advice" | "odds"> {
  const rookie = rookieDraft(snapshot.context);
  const said = answersFor(state, snapshot, managerId, hasTeams, nflTeams, moment);
  const found = rookie ? { ...said, advice: withoutRoles(said.advice) } : said;
  const { status } = found.advice;
  const landed = landedView(state, snapshot, managerId, nflTeams, moment, status);
  if (landed === null) return found;
  const shown = rookie ? { ...landed, role: null } : landed;
  return { ...found, advice: { ...found.advice, landed: shown, connectionLost: cutOff(state) } };
}

function answersFor(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  hasTeams: boolean,
  nflTeams: ReadonlyMap<string, string>,
  moment: AdviceMoment,
): Pick<PanelView, "advice" | "odds"> {
  // The last answers were for a pick before the draft ended; no newer ones are coming.
  if (snapshot.status === "complete") {
    const over = "The draft is over.";
    return { advice: noAdvice("none", over), odds: noOdds("none", over) };
  }
  if (!hasTeams) {
    const why = noOrderYet(snapshot);
    return { advice: noAdvice("noTeam", why), odds: noOdds("noTeam", why) };
  }
  return {
    advice: adviceView(state, snapshot, managerId, nflTeams, moment),
    odds: oddsView(state, snapshot, managerId, nflTeams),
  };
}

/** A board known to be behind is not "Live", whatever the socket says: the dot is
 * amber and says "Behind". */
function notLiveWhenBehind(view: ConnectionView, live: LiveMessage | null): ConnectionView {
  const behind = live !== null && (live.feed === "stopped" || live.snapshot.stale);
  if (view.label !== "Live") return view;
  if (behind) return { ...view, tone: "busy", label: "Behind" };
  // Connected, but there is nothing live to follow until the draft begins.
  return live?.snapshot.status === "pre_draft" ? { ...view, label: "Ready" } : view;
}

/** The channel has stopped for good with the draft still going: what is on screen is
 * an old board, so it has no clock to show. */
function followingStopped(state: DraftState): boolean {
  const { connection } = state;
  return (
    connection.phase === "stopped" &&
    connection.reason !== "finished" &&
    state.live?.snapshot.status !== "complete"
  );
}

/** Who is choosing whom to put up, when the draft's last word on the block says so. */
function choosingSlot(state: DraftState): number | null {
  const news = state.block;
  return news !== null && news.block === null ? (news.nominatingSlot ?? null) : null;
}

/** An ESPN board that is behind has its picks from a room no longer heard, so the time
 * left worked out from them would be a number counting down for an old pick. */
function withoutOldTime(clock: ClockView | null, snapshot: DraftSnapshot): ClockView | null {
  const old = snapshot.stale && snapshot.context.platform === "espn";
  return clock !== null && old ? { ...clock, secondsLeft: null } : clock;
}

/** The clock, unless the board on screen is an old one nothing is updating. */
function shownClock(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nowMs: number,
  lastBid: LastBid | null,
): ClockView | null {
  return followingStopped(state)
    ? null
    : clockView(snapshot, managerId, nowMs - aheadOfSleeper(state), {
        choosing: choosingSlot(state),
        lastBid,
      });
}

/** Words for a chosen team that is not in the draft; null when it is, or none chosen. */
function slotProblemOf(
  slot: number | null,
  managerId: string | null,
  teams: number,
): string | null {
  return slot !== null && managerId === null && teams > 0
    ? `There is no team ${slot} in this draft.`
    : null;
}

export function buildView(
  state: DraftState,
  slot: number | null,
  nowMs: number,
  refind: Refind | null = null,
  lastBid: LastBid | null = null,
): PanelView {
  const snapshot = state.live?.snapshot ?? null;
  const base = connectionView(state.connection, snapshot !== null, {
    now: nowMs,
    statusAt: state.statusAt,
    troubleSince: state.troubleSince,
  });
  const told = bidWords(base, snapshot);
  const connection = notLiveWhenBehind(refind !== null ? refindView(refind) : told, state.live);
  if (snapshot === null || state.live === null) return boardless(connection, slot);
  const managerId = slot === null ? null : (snapshot.context.slotToManagerId[String(slot)] ?? null);
  const nflTeams = knownNflTeams(snapshot, state.advice);
  const teams = teamChoices(snapshot);
  const clock = withoutOldTime(shownClock(state, snapshot, managerId, nowMs, lastBid), snapshot);
  const behind = state.live.feed === "stopped" || snapshot.stale;
  const report = reportView(state, slot);
  const moment = momentOf(clock, nowMs);
  const said = answers(state, snapshot, managerId, teams.length > 0, nflTeams, moment);
  return {
    connection,
    hasBoard: true,
    boardBehind: behind,
    league: snapshot.context.leagueName ?? null,
    teams,
    me: managerId === null || slot === null ? null : myTeam(snapshot, slot, managerId),
    limits: limitNotes(
      snapshot.context,
      snapshot.teams.find((team) => team.managerId === managerId),
    ),
    slotProblem: slotProblemOf(slot, managerId, teams.length),
    ...afterOwnDraft(snapshot, managerId, report, { ...said, clock }),
    hasOdds: snapshot.context.settings.draftType !== "auction",
    opponents: opponentsView(
      snapshot,
      state.report,
      managerId,
      myFollowingPickNo(state, managerId),
      nflTeams,
      { ...state, up: liveBlock(state.block, snapshot, nowMs - aheadOfSleeper(state)) },
    ),
    notices: boardNotices(state.live),
    report,
    keepers: keeperQuery(snapshot, slot),
    byHand: byHandOffer(snapshot, slot, managerId, behind),
    finder: finderBoard(snapshot, clock),
  };
}

type Answers = Pick<PanelView, "advice" | "odds">;

/** The clock, the advice and the team page once the person is done drafting (see
 * `ownDraftEnd`); `yourTeam` null and the rest as given while they are not. */
function afterOwnDraft<T extends Answers>(
  snapshot: DraftSnapshot,
  managerId: string | null,
  report: ReportView | null,
  shown: T & { readonly clock: ClockView | null },
): T & Pick<PanelView, "clock" | "yourTeam"> {
  const end = managerId === null ? null : ownDraftEnd(snapshot, managerId);
  if (managerId === null || end === null) return { ...shown, yourTeam: null };
  const rookie = rookieDraft(snapshot.context);
  const grade = rookie ? "none" : (report?.status ?? "waiting");
  // The last pick is in and the grade isn't: "Draft in progress" would be wrong.
  const clock: ClockView | null =
    shown.clock === null || grade !== "waiting" || !allPicksIn(snapshot)
      ? shown.clock
      : {
          mode: "complete",
          headline: "Draft complete",
          sub: "Working out your grade…",
          secondsLeft: null,
        };
  // The player just taken has his moment first.
  const { landed } = shown.advice;
  const words = end.kind === "full" ? "" : shortWords(end.open, snapshot.context.bestBall);
  return {
    ...shown,
    clock,
    advice: { ...noAdvice("none", words), fresh: true, landed },
    yourTeam:
      end.kind === "full" && landed === null
        ? { line: rookie ? "That was your last pick." : teamLine(snapshot, managerId, grade) }
        : null,
  };
}

/** Who took a player and at what: "Team 7, 6.04" in a snake draft, "Team 1, $27" in an
 * auction (which has no rounds, so a pick label would mean nothing; with no price known,
 * only the team), "Team 1, keeper" for a keeper. */
export function soldBy(team: string, pick: DraftPick, auction: boolean, teams: number): string {
  if (pick.isKeeper) return `${team}, keeper`;
  if (auction) return pick.auctionAmount === null ? team : `${team}, $${pick.auctionAmount}`;
  return `${team}, ${pickLabel(pick.pickNo, teams)}`;
}

/** Going on by hand is offered for a board that is behind, in a snake draft with no keepers
 * that is not over, for a team that is in it. An auction or a keeper draft has no way to
 * be entered by hand. */
export function byHandOffer(
  snapshot: DraftSnapshot,
  slot: number | null,
  managerId: string | null,
  behind: boolean,
): ByHandOffer | null {
  const { context } = snapshot;
  if (!behind || slot === null || managerId === null) return null;
  if (context.settings.draftType !== "snake" || context.keepers.length > 0) return null;
  if (snapshot.status === "complete" || snapshot.picks.some((pick) => pick.isKeeper)) return null;
  return { draftId: context.draftId, slot };
}

/** Who has been taken, for "Gone: Team 7, 6.04", and when the person's turn is new. */
function finderBoard(snapshot: DraftSnapshot, clock: ClockView | null): FinderBoard {
  const byId = managers(snapshot);
  const teams = snapshot.context.settings.teams;
  const auction = snapshot.context.settings.draftType === "auction";
  const taken = snapshot.picks.map((pick) => {
    const team = managerName(byId.get(pick.manager.platformId), pick.draftSlot);
    return {
      playerId: pick.player.platformId,
      key: pick.player.playerKey,
      name: pick.player.name,
      position: pick.player.position,
      by: soldBy(team, pick, auction, teams),
    };
  });
  return {
    taken,
    takenIds: takenPlayers(snapshot),
    mineKey: clock?.mode === "mine" ? `${snapshot.context.draftId}:${snapshot.picks.length}` : null,
  };
}

/** The keeper page's query string for a keeper league's draft that hasn't started:
 * its teams, lineup, scoring, bench, kind of draft, reversal round, the person's spot
 * and budget, and the players already set as their keepers on the board (`k`:
 * `cost|name`, plus `|id` where the id is Sleeper's, which the page compares on). */
/** Teams, lineup, scoring and bench as the keeper page's query names them. */
function leagueShape(context: DraftSnapshot["context"]): Record<string, string> {
  const slots = context.roster.slots;
  const qbs = slots.QB ?? 0;
  const ppr = context.scoring.pointsPerReception;
  return {
    teams: String(context.settings.teams),
    lineup: (slots.SUPER_FLEX ?? 0) > 0 ? "sf" : qbs >= 2 ? "2qb" : "1qb",
    scoring: ppr >= 0.75 ? "ppr" : ppr >= 0.25 ? "half" : "std",
    bench: String(slots.BN ?? 0),
  };
}

/** The person's keepers already on the board, as the keeper page's `k` values. */
function keptOnBoard(picks: readonly DraftPick[], slot: number | null, auction: boolean): string[] {
  const out: string[] = [];
  for (const kept of picks) {
    if (!kept.isKeeper || slot === null || kept.draftSlot !== slot) continue;
    const cost = auction ? kept.auctionAmount : kept.round;
    if (cost === null) continue;
    const id = kept.platform === "sleeper" ? `|${kept.player.platformId}` : "";
    out.push(`${cost}|${kept.player.name}${id}`);
  }
  return out;
}

export function keeperQuery(snapshot: DraftSnapshot, slot: number | null): string | null {
  const { context } = snapshot;
  if (context.leagueKind !== "keeper" || snapshot.status !== "pre_draft") return null;
  const kind = context.settings.draftType;
  const auction = kind === "auction";
  const query = new URLSearchParams({ ...leagueShape(context), type: kind });
  if (!auction && slot !== null) query.set("slot", String(slot));
  if (kind === "snake" && context.settings.reversalRound > 0) {
    query.set("rr", String(context.settings.reversalRound));
  }
  if (auction && context.settings.auctionBudget !== null) {
    query.set("budget", String(context.settings.auctionBudget));
  }
  for (const kept of keptOnBoard(snapshot.picks, slot, auction)) query.append("k", kept);
  return `?${query.toString()}`;
}

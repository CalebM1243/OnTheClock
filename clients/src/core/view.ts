/**
 * Turns what the server sent into what the panel shows: the words, the numbers and
 * which of its states it is in. Pure functions of the state, the person's team and
 * the time, so every screen can be built and checked in a test without a browser.
 *
 * Team and player names come from other people (a team can be called anything).
 * They pass through here as plain strings and are only ever rendered as text.
 */
import type {
  AuctionAdvice,
  AuctionOption,
  AvailabilityReport,
  DraftSnapshot,
  Manager,
  Option,
  OptionFinding,
  Position,
  ServedAdvice,
  TeamState,
} from "./api.gen";
import type { ChannelStatus } from "./channel";
import {
  criterionName,
  managerName,
  ordinal,
  percent,
  pickLabel,
  points,
  safeLink,
  slotName,
  slotsByManager,
} from "./format";
import type { DraftState } from "./state";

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
}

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

export interface OptionRow {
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
}

export interface BestPick {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  readonly projectedPoints: number;
  readonly teamValue: number;
  readonly role: string;
  readonly reasons: readonly string[];
  readonly findings: readonly FindingView[];
}

/** One player in an auction: in dollars. */
export interface AuctionRow {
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
  /** He is worth more to the team than he is likely to go for. */
  readonly bargain: boolean;
}

export interface AuctionView {
  /** "$112 left · 13 spots to fill". */
  readonly budget: string;
  /** The most the team can bid on one player and still fill every spot at $1. */
  readonly maxBid: number;
  /** The most any other team can bid. */
  readonly othersMaxBid: number;
  /** Most worth to the team first. */
  readonly rows: readonly AuctionRow[];
  /** Players to put up: the room will pay more for them than they are worth here. */
  readonly nominate: readonly AuctionRow[];
}

export interface AdviceView {
  /** `ready`: there is advice. `pending`: expected, not here yet. `none`: there is
   * none for this draft, and `reason` says why. `noTeam`: no team chosen. */
  readonly status: "ready" | "pending" | "none" | "noTeam";
  readonly reason: string | null;
  /** False while the advice is for an earlier board than the one shown. */
  readonly fresh: boolean;
  readonly title: string;
  readonly best: BestPick | null;
  readonly others: readonly OptionRow[];
  /** Heading of the odds column, e.g. "There at 4.06"; null when there are no odds. */
  readonly oddsLabel: string | null;
  readonly notes: readonly string[];
  /** In an auction, the value sheet that stands in for the best pick and options. */
  readonly auction: AuctionView | null;
}

export interface OddsRow {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  readonly adp: number;
  readonly next: number;
  readonly following: number | null;
}

export interface OddsView {
  readonly status: "ready" | "pending" | "none" | "noTeam";
  readonly reason: string | null;
  readonly fresh: boolean;
  /** False when the person is on the clock: everyone left is there at this pick. */
  readonly showNext: boolean;
  readonly nextLabel: string | null;
  readonly followingLabel: string | null;
  readonly rows: readonly OddsRow[];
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
  readonly onTheClock: boolean;
  readonly likely: readonly LikelyView[];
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
  /** Chance the team is on autopick; null when unknown. */
  readonly autopick: number | null;
  /** In an auction, "$54 left · bids up to $40"; null otherwise. */
  readonly budget: string | null;
  /** The likeliest picks of the team on the clock, when the server gave them and they
   * are not in `OpponentsView.upcoming` already. */
  readonly likely: readonly LikelyView[];
}

export interface OpponentsView {
  readonly rows: readonly OpponentRow[];
  /** Every other team's pick before the person's next turn, in order, with who it
   * will likely take (empty without fresh predictions, or on the person's turn). */
  readonly upcoming: readonly UpcomingView[];
  /** Why there are no likely picks, when there are none to show. */
  readonly note: string | null;
}

export interface RosterLine {
  readonly name: string;
  readonly position: Position | null;
  readonly pick: string | null;
  readonly keeper: boolean;
}

export interface MyTeamView {
  readonly slot: number;
  readonly name: string;
  readonly roster: readonly RosterLine[];
  /** Starting slots still open, e.g. ["QB", "2 RB", "FLEX"]. */
  readonly needs: readonly string[];
}

export interface PanelView {
  readonly connection: ConnectionView;
  /** False until the first board has arrived. */
  readonly hasBoard: boolean;
  readonly league: string | null;
  readonly teams: readonly TeamChoice[];
  readonly me: MyTeamView | null;
  /** The chosen slot is not a team of this draft. */
  readonly slotProblem: string | null;
  readonly clock: ClockView | null;
  readonly advice: AdviceView;
  readonly odds: OddsView;
  readonly opponents: OpponentsView;
  /** Things the person should know that belong to no tab. */
  readonly notices: readonly string[];
}

// ------------------------------------------------------------------ connection

export function connectionView(status: ChannelStatus, hasBoard: boolean): ConnectionView {
  const plain = { detail: null, canRetry: false, needsSettings: false };
  switch (status.phase) {
    case "idle":
      return { ...plain, tone: "busy", label: "Not connected" };
    case "connecting":
      return { ...plain, tone: "busy", label: status.attempt > 1 ? "Reconnecting" : "Connecting" };
    case "open":
      return { ...plain, tone: "live", label: "Live" };
    case "waiting": {
      const seconds = Math.max(1, Math.round(status.retryInMs / 1000));
      return {
        tone: "problem",
        label: "Reconnecting",
        detail: hasBoard
          ? `Lost the connection. Trying again in ${seconds} s; the board below may be behind.`
          : `Can't reach the server yet. Trying again in ${seconds} s.`,
        canRetry: true,
        needsSettings: false,
      };
    }
    case "stopped":
      switch (status.reason) {
        case "finished":
          return { ...plain, tone: "ended", label: "Draft over" };
        case "unauthorized":
          return {
            tone: "problem",
            label: "Not signed in",
            detail: "The server refused the access token. Check it in the settings.",
            canRetry: true,
            needsSettings: true,
          };
        case "notFound":
          return {
            tone: "problem",
            label: "Not found",
            detail: "The server can't find this draft, or the team you chose is not in it.",
            canRetry: true,
            needsSettings: false,
          };
        case "refused":
          return {
            tone: "problem",
            label: "Refused",
            detail:
              "The server did not accept this version of OnTheClock. Updating the extension should fix it.",
            canRetry: true,
            needsSettings: false,
          };
        case "gaveUp":
          return {
            tone: "problem",
            label: "Offline",
            detail: "The server did not answer after several tries.",
            canRetry: true,
            needsSettings: true,
          };
        case "unconfigured":
          return {
            tone: "problem",
            label: "Not set up",
            detail: `${status.detail || "No server has been set up yet."} Open the settings to connect.`,
            canRetry: false,
            needsSettings: true,
          };
        case "reload":
          return {
            ...plain,
            tone: "problem",
            label: "Reload needed",
            detail: "OnTheClock was updated. Reload this page to reconnect.",
          };
        case "stopped":
          return { ...plain, tone: "busy", label: "Not connected" };
      }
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

function rosterSummary(team: TeamState | undefined): string {
  if (team === undefined) return "No picks yet";
  const parts: string[] = [];
  for (const position of POSITION_ORDER) {
    const count = team.positionCounts[position as Position];
    if (count !== undefined && count > 0) parts.push(`${position} ${count}`);
  }
  return parts.length === 0 ? "No picks yet" : parts.join(" · ");
}

function myTeam(snapshot: DraftSnapshot, slot: number, managerId: string): MyTeamView {
  const teams = snapshot.context.settings.teams;
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  const needs: string[] = [];
  for (const [slotKey, open] of Object.entries(team?.openSlots ?? {})) {
    if (slotKey === "BN" || open === undefined) continue;
    if (open > 0) needs.push(open === 1 ? slotName(slotKey) : `${open} ${slotName(slotKey)}`);
  }
  return {
    slot,
    name: managerName(managers(snapshot).get(managerId), slot),
    roster: (team?.entries ?? []).map((entry) => ({
      name: entry.player.name,
      position: entry.player.position,
      pick: entry.pickNo === null ? null : pickLabel(entry.pickNo, teams),
      keeper: entry.isKeeper,
    })),
    needs,
  };
}

// ------------------------------------------------------------------ the clock

/** Seconds left for the pick on the clock, estimated: the server passes on no clock
 * of the platform's, so this counts from when the last pick was made (the platform's
 * time for it, when it gave one) or else was seen. */
export function estimateSecondsLeft(snapshot: DraftSnapshot, nowMs: number): number | null {
  const timer = snapshot.context.settings.pickTimerSeconds;
  if (snapshot.status !== "drafting" || timer === null || !(timer > 0)) return null;
  const last = snapshot.picks.at(-1);
  const startText =
    last === undefined ? snapshot.context.startTime : (last.pickedAt ?? last.observedAt);
  if (startText === null || startText === undefined) return null;
  const start = Date.parse(startText);
  if (!Number.isFinite(start)) return null;
  const left = timer - (nowMs - start) / 1000;
  // Past zero (autopick is about to fire, or our clock is off) or far beyond the
  // timer (their clock or ours is wrong): say nothing instead of something false.
  if (left < 0 || left > timer + 5) return null;
  return Math.floor(left);
}

/** The clock when no one is on it in order: an auction, or a board without an order. */
function noOrderClock(snapshot: DraftSnapshot): ClockView {
  const auction = snapshot.context.settings.draftType === "auction";
  return {
    mode: "noOrder",
    headline: snapshot.status === "paused" ? "Draft paused" : "Draft in progress",
    sub: `${snapshot.picksMade} ${auction ? "players bought" : "picks made"}`,
    secondsLeft: null,
  };
}

function clockView(
  snapshot: DraftSnapshot,
  managerId: string | null,
  nowMs: number,
): ClockView | null {
  const teams = snapshot.context.settings.teams;
  const up = snapshot.onTheClock;
  const names = managers(snapshot);
  const picking =
    up === null ? null : `${managerName(names.get(up.managerId), up.slot)} is picking`;
  const pickText = up === null ? "" : `Pick ${pickLabel(up.pickNo, teams)}`;
  if (snapshot.status === "complete") {
    return { mode: "complete", headline: "Draft complete", sub: "", secondsLeft: null };
  }
  if (snapshot.status === "pre_draft") {
    const mine = managerId === null ? null : turnOf(snapshot, managerId);
    const first =
      mine?.nextPickNo === null || mine?.nextPickNo === undefined
        ? ""
        : `Your first pick is ${pickLabel(mine.nextPickNo, teams)}`;
    return { mode: "preDraft", headline: "Draft hasn't started", sub: first, secondsLeft: null };
  }
  if (snapshot.context.settings.draftType === "auction" || up === null) {
    return noOrderClock(snapshot);
  }
  const secondsLeft = estimateSecondsLeft(snapshot, nowMs);
  if (snapshot.status === "paused") {
    return { mode: "paused", headline: "Draft paused", sub: pickText, secondsLeft: null };
  }
  if (managerId === null) {
    return { mode: "waiting", headline: picking ?? "", sub: pickText, secondsLeft };
  }
  if (up.managerId === managerId) {
    return {
      mode: "mine",
      headline: "You're on the clock",
      sub: `Round ${up.round}, pick ${up.roundPick} · ${ordinal(up.pickNo)} overall`,
      secondsLeft,
    };
  }
  const mine = turnOf(snapshot, managerId);
  if (mine === undefined || mine.nextPickNo === null || mine.picksBefore === null) {
    return {
      mode: "noPicksLeft",
      headline: "You have no picks left",
      sub: `${pickText} · ${picking ?? ""}`,
      secondsLeft,
    };
  }
  const before = mine.picksBefore;
  return {
    mode: "waiting",
    headline: before === 1 ? "You're up next" : `You're up in ${before} picks`,
    sub: `${pickText} · ${picking ?? ""} · yours is ${pickLabel(mine.nextPickNo, teams)}`,
    secondsLeft,
  };
}

function turnOf(snapshot: DraftSnapshot, managerId: string) {
  return snapshot.turns.find((turn) => turn.managerId === managerId);
}

// ------------------------------------------------------------------ advice

function roleOf(option: Option): string {
  if (option.role === "starter") {
    const slot = option.slot === null ? "" : ` at ${slotName(option.slot)}`;
    return `Starts${slot}`;
  }
  const position = option.position ?? "";
  if (option.depth === null) return `Bench ${position}`.trim();
  return `${ordinal(option.depth)} backup ${position}`.trim();
}

function roleReason(option: Option): string {
  if (option.role === "starter") {
    const slot = option.slot === null ? "your lineup" : `your ${slotName(option.slot)} slot`;
    if (option.replaces !== null && option.replaces !== "") {
      return `Starts in ${slot}, moving ${option.replaces} to the bench.`;
    }
    return `Fills ${slot}.`;
  }
  const position = option.position ?? "player";
  if (option.depth === null) return `Bench depth at ${position}.`;
  return `Bench depth: your ${ordinal(option.depth)} backup ${position}.`;
}

/** From this chance to last (in whole percent, as shown), the best option is said to
 * be in no hurry. */
const SURE_TO_LAST = 90;

/** Plain-word reasons for the best option, from the numbers behind its score. At
 * most three, the most decision-changing first. */
export function reasonsFor(
  best: Option,
  runnerUp: Option | undefined,
  onTheClock: boolean,
  followingLabel: string | null,
  pickLabelText: string | null,
): string[] {
  const reasons: string[] = [];
  const next = followingLabel === null ? "your next pick" : `your next pick (${followingLabel})`;
  if (onTheClock) {
    if (best.stays !== null) {
      if (best.stays < 0.35) {
        reasons.push(`Only ${percent(best.stays)} to still be there at ${next}.`);
      } else if (Math.round(best.stays * 100) >= SURE_TO_LAST) {
        // The pick most worth making now is hardly at risk, so nothing else is more
        // at risk either: which of the two picks gets whom barely matters.
        reasons.push(
          `${percent(best.stays)} to still be there at ${next}. Nothing better is at risk before then, so the order barely matters.`,
        );
      } else if (best.stays > 0.65) {
        reasons.push(
          `${percent(best.stays)} to still be there at ${next}, but still the best value now.`,
        );
      } else {
        reasons.push(`${percent(best.stays)} to still be there at ${next}: about a coin flip.`);
      }
    }
  } else {
    const at = pickLabelText === null ? "your pick" : `your pick (${pickLabelText})`;
    reasons.push(`${percent(best.pHere)} to be there at ${at}.`);
    if (best.pTop !== null) {
      reasons.push(`${percent(best.pTop)} to be your best option when it comes.`);
    }
  }
  reasons.push(roleReason(best));
  if (runnerUp !== undefined && runnerUp.behindBest !== null && runnerUp.behindBest > 0) {
    reasons.push(
      `${points(runnerUp.behindBest)} points of team value ahead of the next option, ${runnerUp.name}.`,
    );
  } else if (best.nextBest !== null && onTheClock) {
    reasons.push(`Your following pick should still add about ${points(best.nextBest)}.`);
  }
  return reasons.slice(0, 3);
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

function researchNote(served: ServedAdvice): string | null {
  const research = served.research;
  if (research === null || research === undefined) return null;
  if (research.used) {
    const newest = research.newest === null ? "" : `, newest from ${research.newest}`;
    return `Adjusted by research on ${research.players} players${newest}.`;
  }
  return research.reason === null || research.reason === undefined
    ? "Research is not being used; these come from projections alone."
    : `Research is not being used: ${research.reason}.`;
}

/** What every advice notes about where its numbers come from. */
function sourceNotes(served: ServedAdvice): string[] {
  const notes: string[] = [];
  const standsInFor = served.projections.standsInFor;
  if (standsInFor !== null && standsInFor !== undefined) {
    // A draft held before its season is projected (a mock draft months ahead).
    const used = served.projections.season ?? "last season's";
    notes.push(`Using ${used} projections: ${standsInFor} projections are not out yet.`);
  }
  const research = researchNote(served);
  if (research !== null) notes.push(research);
  const unknown = served.advice.rosterWithoutProjection.length;
  if (unknown > 0) {
    notes.push(`No projection for ${unknown} of your players; they count as replacement level.`);
  }
  return notes;
}

function auctionRow(option: AuctionOption, nflTeams: ReadonlyMap<string, string>): AuctionRow {
  return {
    playerId: option.playerId,
    name: option.name,
    position: option.position,
    nflTeam: option.nflTeam ?? nflTeams.get(option.playerId) ?? null,
    worth: option.worth,
    price: option.price,
    bidUpTo: option.bidUpTo,
    bargain: option.worth > option.price,
  };
}

function auctionView(
  served: ServedAdvice,
  sheet: AuctionAdvice,
  snapshot: DraftSnapshot,
  nflTeams: ReadonlyMap<string, string>,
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
  const base = {
    fresh: served.advice.engineVersion === snapshot.version,
    title: "Worth to you",
    best: null,
    others: [],
    oddsLabel: null,
    notes: [...notes, ...sourceNotes(served)],
    auction: null,
  };
  if (sheet.spotsLeft === 0) return { ...base, status: "none", reason: "Your roster is full." };
  if (sheet.options.length === 0) {
    return { ...base, status: "none", reason: "No players left to buy." };
  }
  const spots = sheet.spotsLeft === 1 ? "1 spot" : `${sheet.spotsLeft} spots`;
  return {
    ...base,
    status: "ready",
    reason: null,
    auction: {
      budget: `$${sheet.budgetLeft} left · ${spots} to fill`,
      maxBid: sheet.maxBid,
      othersMaxBid: sheet.othersMaxBid,
      rows: sheet.options.map((option) => auctionRow(option, nflTeams)),
      nominate: sheet.nominate.map((option) => auctionRow(option, nflTeams)),
    },
  };
}

function adviceView(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
): AdviceView {
  const empty = {
    fresh: true,
    title: "Advice",
    best: null,
    others: [],
    oddsLabel: null,
    notes: [],
    auction: null,
  };
  if (managerId === null) {
    return { ...empty, status: "noTeam", reason: "Choose your team to get pick advice." };
  }
  const served = state.advice;
  if (served === null || served.advice.managerId !== managerId) {
    if (state.noAdvice !== null) return { ...empty, status: "none", reason: state.noAdvice };
    if (snapshot.status === "complete") {
      return { ...empty, status: "none", reason: "The draft is over." };
    }
    return { ...empty, status: "pending", reason: "Working out your options…" };
  }
  const draft = served.advice;
  const sheet = draft.auction ?? null;
  if (sheet !== null) return auctionView(served, sheet, snapshot, nflTeams);
  const teams = snapshot.context.settings.teams;
  const options = draft.advice.options;
  const onTheClock = draft.onTheClock;
  const mine = draft.pickNo === null ? null : pickLabel(draft.pickNo, teams);
  const following = draft.followingPickNo === null ? null : pickLabel(draft.followingPickNo, teams);
  const hasOdds = served.noOddsBecause === null && options.some((option) => option.stays !== null);
  const notes: string[] = [];
  if (served.noOddsBecause !== null && served.noOddsBecause !== undefined) {
    notes.push(`Ranked by today's value only: ${served.noOddsBecause}.`);
  } else if (!draft.advice.lookedAhead && draft.advice.whyNotAhead) {
    notes.push(`Not compared with your following pick: ${draft.advice.whyNotAhead}.`);
  }
  notes.push(...sourceNotes(served));
  let oddsLabel: string | null = null;
  if (onTheClock) {
    if (hasOdds) oddsLabel = following === null ? "There next pick" : `There at ${following}`;
  } else {
    oddsLabel = mine === null ? "There at your pick" : `There at ${mine}`;
  }
  const first = options[0];
  const title = onTheClock
    ? "Best pick now"
    : mine === null
      ? "Plan for your next pick"
      : `Plan for ${mine}`;
  if (first === undefined) {
    return {
      ...empty,
      status: "none",
      reason: draft.pickNo === null ? "You have no picks left." : "No players left to choose from.",
      notes,
    };
  }
  const row = (option: Option, index: number): OptionRow => ({
    rank: index + 1,
    playerId: option.playerId,
    name: option.name,
    position: option.position,
    nflTeam: option.nflTeam ?? nflTeams.get(option.playerId) ?? null,
    behind: option.behindBest,
    chance: onTheClock ? (hasOdds ? option.stays : null) : option.pHere,
    role: roleOf(option),
    findings: findingViews(option),
  });
  return {
    status: "ready",
    reason: null,
    fresh: draft.engineVersion === snapshot.version,
    title,
    best: {
      playerId: first.playerId,
      name: first.name,
      position: first.position,
      nflTeam: first.nflTeam ?? nflTeams.get(first.playerId) ?? null,
      projectedPoints: first.points,
      teamValue: first.teamValue,
      role: roleOf(first),
      reasons: reasonsFor(first, options[1], onTheClock, hasOdds ? following : null, mine),
      findings: findingViews(first),
    },
    others: options.slice(1).map((option, index) => row(option, index + 1)),
    oddsLabel,
    notes,
    auction: null,
  };
}

// ------------------------------------------------------------------ who lasts

function oddsView(
  state: DraftState,
  snapshot: DraftSnapshot,
  managerId: string | null,
  nflTeams: ReadonlyMap<string, string>,
): OddsView {
  const empty = {
    fresh: true,
    showNext: true,
    nextLabel: null,
    followingLabel: null,
    rows: [],
    notes: [],
  };
  if (managerId === null) {
    return { ...empty, status: "noTeam", reason: "Choose your team to see who will last." };
  }
  const report = state.report;
  if (report === null || report.managerId !== managerId) {
    if (state.noReport !== null) return { ...empty, status: "none", reason: state.noReport };
    if (snapshot.status === "complete") {
      return { ...empty, status: "none", reason: "The draft is over." };
    }
    return { ...empty, status: "pending", reason: "Simulating the picks before yours…" };
  }
  const teams = snapshot.context.settings.teams;
  const notes = [...(report.history?.notes ?? [])];
  if (report.unknownPlayersDrafted > 0) {
    notes.push(`${report.unknownPlayersDrafted} drafted players are unknown to the model.`);
  }
  return {
    status: "ready",
    reason: null,
    fresh: report.engineVersion === snapshot.version,
    showNext: !report.onTheClock,
    nextLabel: report.nextPickNo === null ? null : pickLabel(report.nextPickNo, teams),
    followingLabel:
      report.followingPickNo === null ? null : pickLabel(report.followingPickNo, teams),
    rows: report.players.map((player) => ({
      playerId: player.playerId,
      name: player.name,
      position: player.position,
      nflTeam: teamOf(nflTeams, player.playerId, player.nflTeam),
      adp: player.adp,
      next: player.pNext,
      following: player.pFollowing,
    })),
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
    onTheClock: snapshot.onTheClock?.pickNo === pick.pickNo,
    likely: likelyViews(pick.likely, nflTeams),
  }));
}

/** In an auction, what a team has left and the most it can bid. */
function budgetOf(snapshot: DraftSnapshot, team: TeamState | undefined): string | null {
  if (snapshot.context.settings.draftType !== "auction") return null;
  const left = team?.budgetLeft ?? null;
  const most = team?.maxBid ?? null;
  if (left === null || most === null) return null;
  return team?.rosterSpotsLeft === 0
    ? `$${left} left · roster full`
    : `$${left} left · bids up to $${most}`;
}

function opponentsView(
  snapshot: DraftSnapshot,
  report: AvailabilityReport | null,
  managerId: string | null,
  followingPickNo: number | null,
  nflTeams: ReadonlyMap<string, string>,
): OpponentsView {
  const teams = snapshot.context.settings.teams;
  const names = managers(snapshot);
  const slots = slotsByManager(snapshot.context);
  const outlook = new Map((report?.opponents ?? []).map((o) => [o.managerId, o]));
  const mine = managerId === null ? undefined : turnOf(snapshot, managerId);
  // "Before me" means before the person's next turn that is not already here: on
  // the clock, that is the pick after this one.
  const mineNow = mine !== undefined && mine.nextPickNo === snapshot.onTheClock?.pickNo;
  const myNext = mineNow ? followingPickNo : (mine?.nextPickNo ?? null);
  const fresh = report !== null && report.engineVersion === snapshot.version;
  const mineReport = fresh && report !== null && report.managerId === managerId;
  const upcoming = mineReport ? upcomingViews(snapshot, report, nflTeams) : [];
  const rows: (OpponentRow & { readonly order: number })[] = [];
  for (const turn of snapshot.turns) {
    if (turn.managerId === managerId) continue;
    const onTheClock = snapshot.onTheClock?.managerId === turn.managerId;
    const team = snapshot.teams.find((one) => one.managerId === turn.managerId);
    rows.push({
      managerId: turn.managerId,
      name: managerName(names.get(turn.managerId), slots.get(turn.managerId) ?? null),
      onTheClock,
      nextPick: turn.nextPickNo === null ? null : pickLabel(turn.nextPickNo, teams),
      beforeMe: turn.nextPickNo !== null && myNext !== null && turn.nextPickNo < myNext,
      roster: rosterSummary(team),
      autopick: outlook.get(turn.managerId)?.autopickProbability ?? null,
      budget: budgetOf(snapshot, team),
      likely:
        // The list of picks before the person's turn has this pick too: once there.
        onTheClock && fresh && report !== null && upcoming.length === 0
          ? likelyViews(report.currentPickLikely, nflTeams)
          : [],
      order: turn.nextPickNo ?? Number.MAX_SAFE_INTEGER,
    });
  }
  rows.sort((a, b) => a.order - b.order);
  return {
    rows: rows.map(({ order: _order, ...row }) => row),
    upcoming,
    note: opponentsNote(snapshot, report),
  };
}

function opponentsNote(snapshot: DraftSnapshot, report: AvailabilityReport | null): string | null {
  if (report !== null) return null;
  return snapshot.context.settings.draftType === "auction"
    ? "An auction has no pick order, so there are no likely picks."
    : "Likely picks appear once the predictions are in.";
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

/** The panel before the first board has arrived. */
function noBoardView(connection: ConnectionView, slot: number | null): PanelView {
  const status = slot === null ? "noTeam" : "pending";
  return {
    connection,
    hasBoard: false,
    league: null,
    teams: [],
    me: null,
    slotProblem: null,
    clock: null,
    advice: {
      status,
      reason: slot === null ? "Choose your team to get pick advice." : "Waiting for the board…",
      fresh: true,
      title: "Advice",
      best: null,
      others: [],
      oddsLabel: null,
      notes: [],
      auction: null,
    },
    odds: {
      status,
      reason: slot === null ? "Choose your team to see who will last." : "Waiting for the board…",
      fresh: true,
      showNext: true,
      nextLabel: null,
      followingLabel: null,
      rows: [],
      notes: [],
    },
    opponents: { rows: [], upcoming: [], note: null },
    notices: [],
  };
}

export function buildView(state: DraftState, slot: number | null, nowMs: number): PanelView {
  const snapshot = state.live?.snapshot ?? null;
  const connection = connectionView(state.connection, snapshot !== null);
  if (snapshot === null || state.live === null) return noBoardView(connection, slot);
  const choices = teamChoices(snapshot);
  const managerId = slot === null ? null : (snapshot.context.slotToManagerId[String(slot)] ?? null);
  const slotProblem =
    slot !== null && managerId === null ? `There is no team ${slot} in this draft.` : null;
  const notices: string[] = [];
  if (state.live.feed === "stopped") {
    const why = state.live.feedError ? `: ${state.live.feedError}` : "";
    notices.push(`The server lost track of this draft${why}. This is the last board it saw.`);
  } else if (snapshot.stale) {
    notices.push(
      snapshot.context.platform === "espn"
        ? "Some updates from the ESPN draft room are missing. This board may be a few picks behind."
        : "Sleeper can't be reached right now. This board may be a few picks behind.",
    );
  }
  if (snapshot.context.settings.draftType === "auction") {
    notices.push(
      "An auction has no pick order: no pick odds, and the advice says what players are worth to you.",
    );
  }
  const nflTeams = knownNflTeams(snapshot, state.advice);
  const mine = <T extends { readonly managerId: string }>(of: T | null | undefined): T | null =>
    of !== null && of !== undefined && of.managerId === managerId ? of : null;
  return {
    connection,
    hasBoard: true,
    league: snapshot.context.leagueName ?? null,
    teams: choices,
    me: managerId === null || slot === null ? null : myTeam(snapshot, slot, managerId),
    slotProblem,
    clock: clockView(snapshot, managerId, nowMs),
    advice: adviceView(state, snapshot, managerId, nflTeams),
    odds: oddsView(state, snapshot, managerId, nflTeams),
    opponents: opponentsView(
      snapshot,
      state.report,
      managerId,
      mine(state.report)?.followingPickNo ?? mine(state.advice?.advice)?.followingPickNo ?? null,
      nflTeams,
    ),
    notices,
  };
}

/**
 * What the live channel sends (`WS /api/v1/sleeper/drafts/{id}/channel`), and what a
 * client sends: the hello, then only pick hints (see `ChannelClient.pickSeen`). The bodies are the REST bodies of `/live`,
 * `/availability`, `/advice` and `/block`, typed in `api.gen.ts`.
 *
 * Everything that arrives is checked before the rest of the client sees it. The
 * check is of shape, not of meaning: enough that the code which reads a message
 * can't trip over a missing list or a string where an object should be.
 */
import { mendMessage } from "./message-repair";
import type {
  AuctionBlockNow,
  AvailabilityReport,
  LiveDraft,
  ServedAdvice,
  ServedReport,
} from "./api.gen";
import { isCount, isNumber, isRecord } from "./guards";

export interface Hello {
  readonly token?: string;
  /** The team to predict for (its column on the board). Without it: the board only. */
  readonly slot?: number;
  /** Players per availability report. */
  readonly top?: number;
  /** Ask for pick advice as well (needs `slot`). */
  readonly advice?: boolean;
  readonly adviceTop?: number;
  /** Ask for the draft report once the draft is over (sent before the goodbye). */
  readonly report?: boolean;
}

export type LiveMessage = LiveDraft & {
  readonly type: "live";
  /** The server takes pick hints on the channel (older servers leave this out, and
   * close a channel that sends one). */
  readonly takesHints?: boolean;
  /** The server takes "hidden" and "shown": whether the page is on the screen. */
  readonly takesVisibility?: boolean;
  /** The longest the server lets the connection go without a message (older servers
   * leave this out, and send no beats). */
  readonly beatSeconds?: number;
  /** The server's clock as the message went out, so a device with a wrong clock still
   * counts the pick down (older servers leave it out). */
  readonly sentAt?: string;
};
export interface AvailabilityMessage {
  readonly type: "availability";
  readonly report: AvailabilityReport;
}
export interface UnavailableMessage {
  readonly type: "unavailable";
  readonly detail: string;
}
export type AdviceMessage = ServedAdvice & { readonly type: "advice" };
export interface AdviceUnavailableMessage {
  readonly type: "adviceUnavailable";
  readonly detail: string;
}

/** Every place for advice on the server is taken: the board works, advice comes when a
 * place is free (the server asks again itself every 30 s). */
export interface BusyMessage {
  readonly type: "busy";
  readonly detail: string;
}

/** Once the draft is over: every team graded and the league power-ranked. */
export type ReportMessage = ServedReport & { readonly type: "report" };
export interface ReportUnavailableMessage {
  readonly type: "reportUnavailable";
  readonly detail: string;
}

/** In a Sleeper auction: who is up for bids, as the server's feed last read it. */
export type BlockMessage = AuctionBlockNow & { readonly type: "block" };

/** What a live news check between picks found about a player (servers with the
 * checks on only). It moves no value: the panel shows it on the player. Plain text. */
export interface NewsFlag {
  readonly playerId: string;
  readonly kind: "injury" | "depth_chart" | "holdout" | "suspension" | "trade" | "other";
  readonly severity: "minor" | "major";
  readonly summary: string;
  readonly links: readonly string[];
  readonly checkedAt: string;
}

/** Every flag found so far in this draft (each message replaces the last). */
export interface NewsMessage {
  readonly type: "news";
  readonly flags: readonly NewsFlag[];
}

/** Nothing new; the connection is alive (see `beatSeconds`). The channel client keeps
 * these to itself. */
export interface BeatMessage {
  readonly type: "beat";
}

/** This draft is now followed under another id (an ESPN draft room was reloaded):
 * connect to that one. The server closes this channel right after. */
export interface MovedMessage {
  readonly type: "moved";
  readonly draftId: string;
  /** The column of the followed team there (the draft order may have changed); null
   * when the server doesn't know it. */
  readonly slot: number | null;
}

export type ChannelMessage =
  | LiveMessage
  | AvailabilityMessage
  | UnavailableMessage
  | AdviceMessage
  | AdviceUnavailableMessage
  | BusyMessage
  | ReportMessage
  | ReportUnavailableMessage
  | BlockMessage
  | NewsMessage
  | MovedMessage;

export type ParseResult =
  | {
      readonly ok: true;
      readonly message: ChannelMessage | BeatMessage;
      /** What was left out of the message because it could not be read (see
       * `message-repair.ts`); absent when nothing was. */
      readonly repaired?: readonly string[];
    }
  /** A `type` this client does not know: a newer server. Ignored, not an error. */
  | { readonly ok: false; readonly unknownType: string }
  | { readonly ok: false; readonly unknownType?: undefined; readonly problem: string };

/** The largest message read. A 16-team, 22-round board with every pick is well under
 * 1 MB; anything far past that is not ours. */
export const MAX_MESSAGE_CHARS = 8_000_000;

type Json = Record<string, unknown>;

function need(problems: string[], ok: boolean, what: string): boolean {
  if (!ok) problems.push(what);
  return ok;
}

function isNullOr(value: unknown, check: (value: unknown) => boolean): boolean {
  return value === null || check(value);
}

function isText(value: unknown): value is string {
  return typeof value === "string";
}

/** For fields a server older than this client does not send: absent is fine. */
function isMissingOr(value: unknown, check: (value: unknown) => boolean): boolean {
  return value === undefined || value === null || check(value);
}

function each(
  problems: string[],
  value: unknown,
  what: string,
  check: (item: Json, where: string) => void,
): void {
  if (!need(problems, Array.isArray(value), `${what} is not a list`)) return;
  (value as unknown[]).forEach((item, index) => {
    const where = `${what}[${index}]`;
    if (need(problems, isRecord(item), `${where} is not an object`)) check(item as Json, where);
  });
}

function checkPlayerRef(problems: string[], value: unknown, where: string): void {
  if (!need(problems, isRecord(value), `${where} is not an object`)) return;
  const player = value as Json;
  need(problems, isText(player.name), `${where}.name`);
  need(problems, isText(player.playerKey), `${where}.playerKey`);
  need(problems, isNullOr(player.position, isText), `${where}.position`);
  need(problems, isNullOr(player.nflTeam, isText), `${where}.nflTeam`);
}

function checkSnapshot(problems: string[], value: unknown): void {
  if (!need(problems, isRecord(value), "snapshot is not an object")) return;
  const snapshot = value as Json;
  need(problems, isCount(snapshot.version), "snapshot.version");
  need(problems, isText(snapshot.status), "snapshot.status");
  need(problems, typeof snapshot.stale === "boolean", "snapshot.stale");
  need(problems, isCount(snapshot.picksMade), "snapshot.picksMade");
  need(problems, isNullOr(snapshot.picksLeft, isCount), "snapshot.picksLeft");
  const context = snapshot.context;
  if (need(problems, isRecord(context), "snapshot.context is not an object")) {
    const c = context as Json;
    need(problems, isText(c.draftId), "context.draftId");
    need(problems, isText(c.season), "context.season");
    need(problems, isRecord(c.slotToManagerId), "context.slotToManagerId");
    if (isRecord(c.slotToManagerId)) {
      need(
        problems,
        Object.values(c.slotToManagerId).every(isText),
        "context.slotToManagerId values",
      );
    }
    if (need(problems, isRecord(c.settings), "context.settings is not an object")) {
      const s = c.settings as Json;
      need(problems, isText(s.draftType), "settings.draftType");
      need(problems, isCount(s.teams) && s.teams >= 1, "settings.teams");
      need(problems, isCount(s.rounds), "settings.rounds");
      need(problems, isNullOr(s.pickTimerSeconds, isNumber), "settings.pickTimerSeconds");
    }
    if (need(problems, isRecord(c.roster), "context.roster is not an object")) {
      need(problems, isRecord((c.roster as Json).slots), "roster.slots");
    }
    each(problems, c.managers, "context.managers", (manager, where) => {
      need(problems, isText(manager.platformId), `${where}.platformId`);
      need(problems, isNullOr(manager.displayName, isText), `${where}.displayName`);
      need(problems, isNullOr(manager.teamName, isText), `${where}.teamName`);
      need(problems, isNullOr(manager.draftSlot, isCount), `${where}.draftSlot`);
    });
  }
  each(problems, snapshot.picks, "snapshot.picks", (pick, where) => {
    need(problems, isCount(pick.pickNo), `${where}.pickNo`);
    need(problems, isCount(pick.round), `${where}.round`);
    need(problems, isCount(pick.draftSlot), `${where}.draftSlot`);
    need(problems, isText(pick.observedAt), `${where}.observedAt`);
    need(problems, isMissingOr(pick.pickedAt, isText), `${where}.pickedAt`);
    need(problems, typeof pick.isKeeper === "boolean", `${where}.isKeeper`);
    if (need(problems, isRecord(pick.manager), `${where}.manager is not an object`)) {
      need(problems, isText((pick.manager as Json).platformId), `${where}.manager.platformId`);
    }
    checkPlayerRef(problems, pick.player, `${where}.player`);
  });
  each(problems, snapshot.teams, "snapshot.teams", (team, where) => {
    need(problems, isText(team.managerId), `${where}.managerId`);
    need(problems, isRecord(team.openSlots), `${where}.openSlots`);
    need(problems, isRecord(team.positionCounts), `${where}.positionCounts`);
    need(problems, isCount(team.rosterSpotsLeft), `${where}.rosterSpotsLeft`);
    each(problems, team.entries, `${where}.entries`, (entry, at) => {
      checkPlayerRef(problems, entry.player, `${at}.player`);
      need(problems, isNullOr(entry.pickNo, isCount), `${at}.pickNo`);
    });
  });
  each(problems, snapshot.turns, "snapshot.turns", (turn, where) => {
    need(problems, isText(turn.managerId), `${where}.managerId`);
    need(problems, isNullOr(turn.nextPickNo, isCount), `${where}.nextPickNo`);
    need(problems, isNullOr(turn.picksBefore, isCount), `${where}.picksBefore`);
  });
  if (snapshot.onTheClock !== null) {
    if (need(problems, isRecord(snapshot.onTheClock), "snapshot.onTheClock is not an object")) {
      const up = snapshot.onTheClock as Json;
      need(problems, isCount(up.pickNo), "onTheClock.pickNo");
      need(problems, isCount(up.round), "onTheClock.round");
      need(problems, isCount(up.roundPick), "onTheClock.roundPick");
      need(problems, isCount(up.slot), "onTheClock.slot");
      need(problems, isText(up.managerId), "onTheClock.managerId");
    }
  }
}

function isChance(value: unknown): boolean {
  return isNumber(value) && value >= 0 && value <= 1;
}

function checkLikely(problems: string[], likely: Json, where: string): void {
  need(problems, isText(likely.playerId), `${where}.playerId`);
  need(problems, isText(likely.name), `${where}.name`);
  need(problems, isNullOr(likely.position, isText), `${where}.position`);
  need(problems, isMissingOr(likely.nflTeam, isText), `${where}.nflTeam`);
  need(problems, isChance(likely.probability), `${where}.probability`);
}

function checkReport(problems: string[], value: unknown): void {
  if (!need(problems, isRecord(value), "report is not an object")) return;
  const report = value as Json;
  need(problems, isCount(report.engineVersion), "report.engineVersion");
  need(problems, isText(report.managerId), "report.managerId");
  need(problems, typeof report.onTheClock === "boolean", "report.onTheClock");
  need(problems, isNullOr(report.nextPickNo, isCount), "report.nextPickNo");
  need(problems, isNullOr(report.followingPickNo, isCount), "report.followingPickNo");
  need(problems, isCount(report.picksBeforeNext), "report.picksBeforeNext");
  each(problems, report.players, "report.players", (player, where) => {
    need(problems, isText(player.playerId), `${where}.playerId`);
    need(problems, isText(player.name), `${where}.name`);
    need(problems, isNullOr(player.position, isText), `${where}.position`);
    need(problems, isMissingOr(player.nflTeam, isText), `${where}.nflTeam`);
    need(problems, isNumber(player.adp), `${where}.adp`);
    need(problems, isChance(player.pNext), `${where}.pNext`);
    need(problems, isNullOr(player.pFollowing, isChance), `${where}.pFollowing`);
  });
  each(problems, report.opponents, "report.opponents", (opponent, where) => {
    need(problems, isText(opponent.managerId), `${where}.managerId`);
    need(problems, isCount(opponent.picksBeforeNext), `${where}.picksBeforeNext`);
    need(problems, isNullOr(opponent.autopickProbability, isChance), `${where}.autopick`);
  });
  each(problems, report.currentPickLikely, "report.currentPickLikely", (likely, where) =>
    checkLikely(problems, likely, where),
  );
  if (report.upcomingPicks !== undefined) {
    each(problems, report.upcomingPicks, "report.upcomingPicks", (pick, where) => {
      need(problems, isCount(pick.pickNo), `${where}.pickNo`);
      need(problems, isText(pick.managerId), `${where}.managerId`);
      need(problems, isCount(pick.teamSlot), `${where}.teamSlot`);
      each(problems, pick.likely, `${where}.likely`, (likely, at) =>
        checkLikely(problems, likely, at),
      );
    });
  }
  if (report.history !== null && report.history !== undefined) {
    if (need(problems, isRecord(report.history), "report.history is not an object")) {
      const notes = (report.history as Json).notes;
      need(problems, Array.isArray(notes) && notes.every(isText), "report.history.notes");
    }
  }
}

/** Where the numbers came from, which every advice and report notes. */
function checkProjections(problems: string[], value: unknown): void {
  if (!need(problems, isRecord(value), "projections is not an object")) return;
  const projections = value as Json;
  need(problems, isNullOr(projections.season, isText), "projections.season");
  need(problems, isNullOr(projections.source, isText), "projections.source");
  // Absent on a server from before stand-in seasons: that is not a fault.
  need(
    problems,
    projections.standsInFor === undefined || isNullOr(projections.standsInFor, isText),
    "projections.standsInFor",
  );
  // Absent on a server from before kept copies.
  need(
    problems,
    projections.unread === undefined || typeof projections.unread === "boolean",
    "projections.unread",
  );
  need(
    problems,
    projections.daysOld === undefined ||
      projections.daysOld === null ||
      typeof projections.daysOld === "number",
    "projections.daysOld",
  );
  need(
    problems,
    projections.readAt === undefined || isNullOr(projections.readAt, isText),
    "projections.readAt",
  );
  // Sent only by a server that mixes expert ranks into its projections.
  const ranks = projections.expertRanks;
  need(
    problems,
    ranks === undefined ||
      ranks === null ||
      (isRecord(ranks) &&
        typeof ranks.used === "boolean" &&
        typeof ranks.weight === "number" &&
        isNullOr(ranks.scraped, isText) &&
        isNullOr(ranks.reason, isText)),
    "projections.expertRanks",
  );
}

/** A dynasty draft's ages and later seasons, as the panel shows them. */
function checkDynasty(problems: string[], value: unknown): void {
  if (!need(problems, isRecord(value), "dynasty is not an object")) return;
  const dynasty = value as Json;
  need(problems, isText(dynasty.kind), "dynasty.kind");
  need(problems, isText(dynasty.pool), "dynasty.pool");
  need(problems, typeof dynasty.calibrated === "boolean", "dynasty.calibrated");
  each(problems, dynasty.players, "dynasty.players", (player, where) => {
    need(problems, isText(player.playerId), `${where}.playerId`);
    need(problems, isNullOr(player.age, isNumber), `${where}.age`);
    need(
      problems,
      Array.isArray(player.seasons) && player.seasons.every(isNumber),
      `${where}.seasons`,
    );
  });
}

function checkAdvice(problems: string[], message: Json): void {
  need(problems, isNullOr(message.noOddsBecause, isText), "noOddsBecause");
  // Absent on a server from before the whole-draft check was announced.
  if (message.planPending !== undefined) {
    need(problems, typeof message.planPending === "boolean", "planPending");
  }
  // Absent on a server from before injury statuses.
  if (message.injuries !== undefined) {
    const injuries = message.injuries;
    need(problems, isRecord(injuries) && Object.values(injuries).every(isText), "injuries");
  }
  if (message.research !== null && message.research !== undefined) {
    if (need(problems, isRecord(message.research), "research is not an object")) {
      const research = message.research as Json;
      need(problems, typeof research.used === "boolean", "research.used");
      need(problems, isNullOr(research.reason, isText), "research.reason");
    }
  }
  checkProjections(problems, message.projections);
  // Absent on a server from before dynasty drafts: that is not a fault.
  if (message.dynasty !== null && message.dynasty !== undefined) {
    checkDynasty(problems, message.dynasty);
  }
  if (!need(problems, isRecord(message.advice), "advice is not an object")) return;
  const draft = message.advice as Json;
  need(problems, isCount(draft.engineVersion), "advice.engineVersion");
  need(
    problems,
    Array.isArray(draft.rosterWithoutProjection) && draft.rosterWithoutProjection.every(isText),
    "advice.rosterWithoutProjection",
  );
  need(problems, isText(draft.managerId), "advice.managerId");
  need(problems, typeof draft.onTheClock === "boolean", "advice.onTheClock");
  need(problems, isNullOr(draft.pickNo, isCount), "advice.pickNo");
  need(problems, isNullOr(draft.followingPickNo, isCount), "advice.followingPickNo");
  // Absent from an older server.
  need(
    problems,
    draft.waitingPickNo === undefined || isNullOr(draft.waitingPickNo, isCount),
    "advice.waitingPickNo",
  );
  if (!need(problems, isRecord(draft.advice), "advice.advice is not an object")) return;
  const advice = draft.advice as Json;
  need(problems, typeof advice.lookedAhead === "boolean", "advice.lookedAhead");
  need(problems, isNullOr(advice.whyNotAhead, isText), "advice.whyNotAhead");
  need(
    problems,
    Array.isArray(advice.openSlots) && advice.openSlots.every(isText),
    "advice.openSlots",
  );
  if (advice.nextPicks !== undefined) checkNextPicks(problems, advice.nextPicks);
  each(problems, advice.options, "advice.options", (option, where) => {
    need(problems, isText(option.playerId), `${where}.playerId`);
    need(problems, isText(option.name), `${where}.name`);
    need(problems, isNullOr(option.position, isText), `${where}.position`);
    need(problems, isNumber(option.points), `${where}.points`);
    need(problems, isNumber(option.teamValue), `${where}.teamValue`);
    need(problems, isNumber(option.score), `${where}.score`);
    need(problems, isText(option.role), `${where}.role`);
    need(problems, isNullOr(option.slot, isText), `${where}.slot`);
    need(problems, isNullOr(option.depth, isCount), `${where}.depth`);
    need(problems, isNullOr(option.replaces, isText), `${where}.replaces`);
    need(problems, isChance(option.pHere), `${where}.pHere`);
    need(problems, isNullOr(option.stays, isChance), `${where}.stays`);
    need(problems, isNullOr(option.nextBest, isNumber), `${where}.nextBest`);
    need(problems, isNullOr(option.behindBest, isNumber), `${where}.behindBest`);
    need(problems, isNullOr(option.pTop, isChance), `${where}.pTop`);
    need(problems, isNullOr(option.value, isNumber), `${where}.value`);
    need(problems, isMissingOr(option.nflTeam, isText), `${where}.nflTeam`);
    if (option.findings !== undefined) {
      each(problems, option.findings, `${where}.findings`, (finding, at) => {
        need(problems, isText(finding.criterion), `${at}.criterion`);
        need(problems, isText(finding.summary), `${at}.summary`);
        need(problems, isChance(finding.confidence), `${at}.confidence`);
        need(problems, isNumber(finding.pointsChange), `${at}.pointsChange`);
        need(problems, isNullOr(finding.games, isNumber), `${at}.games`);
        need(problems, Array.isArray(finding.links) && finding.links.every(isText), `${at}.links`);
      });
    }
  });
}

function checkNextPicks(problems: string[], value: unknown): void {
  each(problems, value, "advice.nextPicks", (option, where) => {
    need(problems, isText(option.playerId), `${where}.playerId`);
    each(problems, option.turns, `${where}.turns`, (turn, at) => {
      need(problems, isCount(turn.pickNo), `${at}.pickNo`);
      need(problems, isText(turn.position), `${at}.position`);
      need(problems, isCount(turn.runs), `${at}.runs`);
      need(problems, isCount(turn.times), `${at}.times`);
      each(problems, turn.players, `${at}.players`, (player, one) => {
        need(problems, isText(player.playerId), `${one}.playerId`);
        need(problems, isText(player.name), `${one}.name`);
        need(problems, isCount(player.times), `${one}.times`);
      });
    });
  });
}

function checkMarketPick(problems: string[], value: unknown, where: string): void {
  if (value === null) return;
  if (!need(problems, isRecord(value), `${where} is not an object`)) return;
  const pick = value as Json;
  need(problems, isText(pick.playerName), `${where}.playerName`);
  need(problems, isNullOr(pick.position, isText), `${where}.position`);
  need(problems, isNumber(pick.adp), `${where}.adp`);
  need(problems, isNumber(pick.gain), `${where}.gain`);
  need(problems, isNullOr(pick.pickNo, isCount), `${where}.pickNo`);
  need(problems, isNullOr(pick.paid, isCount), `${where}.paid`);
  need(problems, isNullOr(pick.expectedPrice, isNumber), `${where}.expectedPrice`);
}

function checkTeamReport(problems: string[], team: Json, where: string): void {
  need(problems, isText(team.managerId), `${where}.managerId`);
  need(problems, isNullOr(team.slot, isCount), `${where}.slot`);
  need(problems, isText(team.name), `${where}.name`);
  need(problems, isCount(team.powerRank), `${where}.powerRank`);
  need(problems, isText(team.grade), `${where}.grade`);
  for (const key of ["points", "pointsLow", "pointsHigh"] as const) {
    need(problems, isNumber(team[key]), `${where}.${key}`);
  }
  need(problems, isChance(team.winRate), `${where}.winRate`);
  need(problems, isNullOr(team.playoffs, isChance), `${where}.playoffs`);
  need(problems, isNullOr(team.title, isChance), `${where}.title`);
  need(problems, isCount(team.finishBest), `${where}.finishBest`);
  need(problems, isCount(team.finishWorst), `${where}.finishWorst`);
  for (const key of ["strengths", "weakSpots", "withoutProjection"] as const) {
    const list = team[key];
    need(problems, Array.isArray(list) && list.every(isText), `${where}.${key}`);
  }
  each(problems, team.lineup, `${where}.lineup`, (slot, at) => {
    need(problems, isText(slot.label), `${at}.label`);
    need(problems, isText(slot.slot), `${at}.slot`);
    need(problems, isNullOr(slot.playerName, isText), `${at}.playerName`);
    need(problems, isNumber(slot.points), `${at}.points`);
    need(problems, isCount(slot.leagueRank), `${at}.leagueRank`);
  });
  if (team.market === null) return;
  if (!need(problems, isRecord(team.market), `${where}.market is not an object`)) return;
  const market = team.market as Json;
  need(problems, market.unit === "picks" || market.unit === "dollars", `${where}.market.unit`);
  need(problems, isNumber(market.gain), `${where}.market.gain`);
  need(problems, isCount(market.leagueRank), `${where}.market.leagueRank`);
  checkMarketPick(problems, market.bestValue, `${where}.market.bestValue`);
  checkMarketPick(problems, market.biggestReach, `${where}.market.biggestReach`);
}

function checkDraftReport(problems: string[], message: Json): void {
  checkProjections(problems, message.projections);
  if (!need(problems, isRecord(message.report), "report is not an object")) return;
  const report = message.report as Json;
  need(problems, isText(report.draftId), "report.draftId");
  need(problems, isCount(report.engineVersion), "report.engineVersion");
  need(problems, isText(report.draftType), "report.draftType");
  need(problems, isCount(report.seasons), "report.seasons");
  need(problems, isCount(report.regularWeeks), "report.regularWeeks");
  need(problems, isNullOr(report.playoffTeams, isCount), "report.playoffTeams");
  // Absent from servers before the league's own season was read.
  for (const key of ["leagueSettings", "reseed", "medianGame", "guillotine"] as const) {
    need(
      problems,
      isMissingOr(report[key], (v) => typeof v === "boolean"),
      `report.${key}`,
    );
  }
  need(
    problems,
    isMissingOr(
      report.roundWeeks,
      (weeks) => Array.isArray(weeks) && weeks.length <= 8 && weeks.every(isCount),
    ),
    "report.roundWeeks",
  );
  need(problems, isMissingOr(report.divisions, isCount), "report.divisions");
  each(problems, report.teams, "report.teams", (team, where) =>
    checkTeamReport(problems, team, where),
  );
}

function isTime(value: unknown): boolean {
  return typeof value === "string" && value.length <= 40 && Number.isFinite(Date.parse(value));
}

function checkBlock(problems: string[], value: Json): void {
  need(problems, isNullOr(value.at, isTime), "at");
  need(problems, isTime(value.sentAt), "sentAt");
  // Absent on a server from before it said whose turn it is to put a player up.
  if (value.nominatingSlot !== undefined) {
    need(problems, isNullOr(value.nominatingSlot, isCount), "nominatingSlot");
  }
  const block = value.block;
  if (block === null) return;
  if (!isRecord(block)) {
    problems.push("block");
    return;
  }
  need(problems, isText(block.platformId), "block.platformId");
  need(problems, isText(block.playerKey), "block.playerKey");
  need(problems, isCount(block.bid), "block.bid");
  need(problems, isNullOr(block.bidderSlot, isCount), "block.bidderSlot");
  need(problems, isNullOr(block.nominatorSlot, isCount), "block.nominatorSlot");
  need(problems, isNullOr(block.endsAt, isTime), "block.endsAt");
}

const NEWS_KINDS = new Set(["injury", "depth_chart", "holdout", "suspension", "trade", "other"]);
/** More flags than one draft's checks can find: not ours. */
export const MAX_NEWS_FLAGS = 100;

function checkNewsFlag(problems: string[], flag: unknown, where: string): void {
  if (!isRecord(flag)) {
    problems.push(where);
    return;
  }
  need(problems, isText(flag.playerId), `${where}.playerId`);
  need(problems, typeof flag.kind === "string" && NEWS_KINDS.has(flag.kind), `${where}.kind`);
  need(problems, flag.severity === "minor" || flag.severity === "major", `${where}.severity`);
  need(problems, isText(flag.summary) && flag.summary.length <= 600, `${where}.summary`);
  need(
    problems,
    Array.isArray(flag.links) && flag.links.length <= 3 && flag.links.every(isText),
    `${where}.links`,
  );
  need(problems, isTime(flag.checkedAt), `${where}.checkedAt`);
}

function checkNews(problems: string[], value: Json): void {
  const flags = value.flags;
  if (!Array.isArray(flags) || flags.length > MAX_NEWS_FLAGS) {
    problems.push("flags");
    return;
  }
  flags.forEach((flag, index) => checkNewsFlag(problems, flag, `flags[${index}]`));
}

const isMinute = (value: unknown) => value === null || (isCount(value) && value < 1440);

function checkLive(problems: string[], value: Json): void {
  need(
    problems,
    value.feed === "following" || value.feed === "finished" || value.feed === "stopped",
    "feed",
  );
  need(problems, isNullOr(value.feedError, isText), "feedError");
  need(
    problems,
    isMissingOr(value.takesHints, (v) => typeof v === "boolean"),
    "takesHints",
  );
  need(
    problems,
    isMissingOr(value.takesVisibility, (v) => typeof v === "boolean"),
    "takesVisibility",
  );
  need(problems, isMissingOr(value.beatSeconds, isNumber), "beatSeconds");
  need(problems, isMissingOr(value.sentAt, isTime), "sentAt");
  need(problems, isMissingOr(value.pauseStartMinute, isMinute), "pauseStartMinute");
  need(problems, isMissingOr(value.pauseEndMinute, isMinute), "pauseEndMinute");
  checkSnapshot(problems, value.snapshot);
}

function checkMoved(problems: string[], value: Json): void {
  need(
    problems,
    typeof value.draftId === "string" && /^espn-[0-9a-f]{32}$/.test(value.draftId),
    "moved.draftId is not an ESPN feed id",
  );
  const { slot } = value;
  need(
    problems,
    slot === null || (isCount(slot) && slot >= 1 && slot <= 64),
    "moved.slot is not a column",
  );
}

/** Check a message's body by its type. False for a type this client doesn't know. */
function checkBody(problems: string[], type: string, value: Json): boolean {
  switch (type) {
    case "live":
      checkLive(problems, value);
      return true;
    case "availability":
      checkReport(problems, value.report);
      return true;
    case "advice":
      checkAdvice(problems, value);
      return true;
    case "report":
      checkDraftReport(problems, value);
      return true;
    case "unavailable":
    case "adviceUnavailable":
    case "busy":
    case "reportUnavailable":
      need(problems, isText(value.detail), "detail");
      return true;
    case "block":
      checkBlock(problems, value);
      return true;
    case "news":
      checkNews(problems, value);
      return true;
    case "moved":
      checkMoved(problems, value);
      return true;
    case "beat":
      return true;
    default:
      return false;
  }
}

/** Read one message off the channel. Never throws. */
export function parseMessage(text: unknown): ParseResult {
  if (typeof text !== "string") return { ok: false, problem: "not a text message" };
  if (text.length > MAX_MESSAGE_CHARS) return { ok: false, problem: "message too large" };
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return { ok: false, problem: "not JSON" };
  }
  if (!isRecord(value)) return { ok: false, problem: "not an object" };
  const type = value.type;
  if (typeof type !== "string") return { ok: false, problem: "no type" };
  const problems: string[] = [];
  // Optional parts first: what cannot be read there is left out, not a reason to refuse.
  const repaired = mendMessage(type, value);
  if (!checkBody(problems, type, value)) return { ok: false, unknownType: type.slice(0, 40) };
  if (problems.length > 0) {
    const shown = problems.slice(0, 3).join("; ");
    const more = problems.length > 3 ? ` (+${problems.length - 3} more)` : "";
    return { ok: false, problem: `bad ${type} message: ${shown}${more}` };
  }
  const message = value as unknown as ChannelMessage | BeatMessage;
  return repaired.length === 0 ? { ok: true, message } : { ok: true, message, repaired };
}

/** The hello as the server wants it. Throws on values the server would refuse, so a
 * mistake shows up where it is made and not as a closed socket. */
export function encodeHello(hello: Hello): string {
  const out: Record<string, unknown> = {};
  if (hello.token !== undefined && hello.token !== "") out.token = hello.token;
  if (hello.slot !== undefined) out.slot = wholeNumber("slot", hello.slot, 1, 64);
  if (hello.top !== undefined) out.top = wholeNumber("top", hello.top, 1, 1000);
  if (hello.advice) {
    if (hello.slot === undefined) throw new RangeError("advice needs a slot");
    out.advice = true;
    if (hello.adviceTop !== undefined) {
      out.adviceTop = wholeNumber("adviceTop", hello.adviceTop, 1, 200);
    }
  }
  if (hello.report) out.report = true;
  const text = JSON.stringify(out);
  // The Docker image's web server refuses messages over 4 KB (close code 1009).
  if (text.length > 2000) throw new RangeError("hello too large (is the token right?)");
  return text;
}

/** `value` if it is a whole number from `low` to `high`; else a RangeError naming it. */
function wholeNumber(name: string, value: number, low: number, high: number): number {
  if (!Number.isInteger(value) || value < low || value > high) {
    throw new RangeError(`${name} must be a whole number from ${String(low)} to ${String(high)}`);
  }
  return value;
}

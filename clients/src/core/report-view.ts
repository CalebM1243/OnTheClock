/**
 * The draft report as the panel shows it: every team's grade, odds and power rank,
 * the person's own team first, and the words that keep it honest. All wording is here;
 * the panel only renders it.
 */
import type {
  DraftReport,
  DraftSnapshot,
  MarketPick,
  MarketView,
  Position,
  ServedReport,
  TeamReport,
} from "./api.gen";
import { gradeTone, type GradeTone } from "./grade-tone";
import { leftRows, type LeftRow } from "./left-over";
import { spentView, type SpentView } from "./auction-floor";
import { Position_VALUES } from "./api.gen";
import { ordinal, percent, slotName } from "./format";
import { DEFENDER_SLOTS } from "./idp";
import { rookieDraft } from "./rookie";
import { ESPN_FEED_ID } from "./ids";
import type { OwnGrade } from "./grade-card";
import type { DraftState } from "./state";
import { unappliedNote } from "./unapplied";

export { gradeTone, type GradeTone } from "./grade-tone";

/** A drafted player as a row shows him: enough for his picture, position and team. */
export interface ReportPlayer {
  /** "" when the board can't say which player the name is: his letters, no picture. */
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly team: string | null;
}

/** The team's best value or biggest reach. */
export interface ReportPick {
  readonly what: string;
  readonly player: ReportPlayer;
  /** "pick 123, usually 97", or the auction's two prices. */
  readonly words: string;
}

/** One of the league's steals or reaches. */
export interface ReportSwing {
  readonly key: string;
  readonly player: ReportPlayer;
  /** Who took him. */
  readonly team: string;
  readonly mine: boolean;
  /** "pick 61, usually 38", or the auction's two prices. */
  readonly words: string;
  /** What the copied text says: the league's own pick or price, without the platform's
   * average, which stays on the signed-in screen. */
  readonly copied: string;
}

export interface ReportSlotRow {
  readonly key: string;
  readonly label: string;
  /** Who fills it; null for the bench and for a spot left to the waiver wire. */
  readonly who: ReportPlayer | null;
  /** The position the spot itself names; null for the bench and a flex spot, which take several. */
  readonly spot: Position | null;
  /** Nobody on the team fills this spot. */
  readonly open: boolean;
  /** His name, or what stands in for one. */
  readonly player: string;
  readonly points: string;
  readonly rank: string;
  readonly tone: "strong" | "weak" | null;
}

export interface ReportTeamRow {
  readonly key: string;
  readonly rank: number;
  readonly name: string;
  readonly mine: boolean;
  readonly grade: string;
  readonly gradeTone: GradeTone;
  readonly winRate: string;
  readonly playoffs: string | null;
  readonly title: string | null;
  readonly points: string;
  readonly pointsRange: string;
  readonly finish: string;
  readonly market: string | null;
  readonly bestValue: ReportPick | null;
  readonly reach: ReportPick | null;
  readonly lineup: readonly ReportSlotRow[];
  readonly missing: string | null;
}

export interface ReportView {
  /** "ready": the report is in. "waiting": the draft is over and it is on its way.
   * "none": the server said why there is none. */
  readonly status: "ready" | "waiting" | "none";
  /** Changes with each new report (the panel opens the report tab once per key). */
  readonly key: string;
  readonly message: string | null;
  readonly rows: readonly ReportTeamRow[];
  readonly mine: ReportTeamRow | null;
  /** The lowest score is out each week: no weekly games and no playoffs to speak of (#1627). */
  readonly guillotine: boolean;
  /** The weeks the projected points are for. */
  readonly weeks: number;
  /** The draft belongs to a league, so there is a season to go on to. */
  readonly inLeague: boolean;
  /** The ESPN league's number, when the draft is an ESPN league's. */
  readonly espnLeague?: string;
  /** The person's own grade as a picture to share; null when their team isn't known. */
  readonly gradeCard: OwnGrade | null;
  /** After an auction, where the person's money went. */
  readonly spent?: SpentView | null;
  /** One line about the person's team, for the top of the tab. */
  readonly headline: string | null;
  /** In a dynasty league, the one season the grades are for; else null. */
  readonly onlySeason: string | null;
  /** What is unusual about this report's numbers: always in view. */
  readonly notes: readonly string[];
  /** How the grades work, for the fold. */
  readonly how: readonly string[];
  /** The power ranking as plain text, for the person to copy and share. */
  readonly shareText: string;
  /** The best players nobody took; none in a report without the list. */
  readonly left: readonly LeftRow[];
  /** The draft's season, which a list of byes must match. */
  readonly season: string;
  /** The league's biggest steals and earliest reaches; none in a report without them. */
  readonly steals: readonly ReportSwing[];
  readonly reaches: readonly ReportSwing[];
  /** What the two lists are measured against. */
  readonly swingNote: string;
  /** Whose average picks the picks are held against. */
  readonly picksFrom?: "sleeper" | "ffc";
}

const WAITING = "The draft is over. Working out the draft report…";

function isOver(snapshot: DraftSnapshot | null, feed: string | undefined): boolean {
  return feed === "finished" || snapshot?.status === "complete";
}

const SLOT_WORDS: Readonly<Record<string, string>> = {
  BN: "Bench depth",
  FLEX: "Flex",
  SUPER_FLEX: "Superflex",
  WRRB_FLEX: "WR/RB flex",
  REC_FLEX: "WR/TE flex",
  IDP_FLEX: "IDP flex",
};

/** "RB2", "Flex", "Bench depth": a lineup slot as the person reads it. The server's
 * label is the slot's name plus, where the lineup has several, which one. */
export function slotLabel(slot: string, label: string): string {
  const which = label.startsWith(slot) ? label.slice(slot.length) : "";
  const word = SLOT_WORDS[slot];
  if (word === undefined) return slot === "BN" ? "Bench depth" : `${slotName(slot)}${which}`;
  return which === "" ? word : `${word} ${which}`;
}

/** Finds a team's player on the final board by the name the report gives. */
type Finder = (name: string, position: Position | null) => ReportPlayer;

function finderFor(snapshot: DraftSnapshot | null, managerId: string): Finder {
  const entries = snapshot?.teams.find((team) => team.managerId === managerId)?.entries ?? [];
  return (name, position) => {
    const found = entries.filter((entry) => entry.player.name === name);
    // Two of one name on one team: a picture could be the other man's, so neither gets one.
    const player = found.length === 1 ? found[0]?.player : undefined;
    return {
      playerId: player?.playerKey ?? "",
      name,
      position: player?.position ?? position,
      team: player?.nflTeam ?? null,
    };
  };
}

/** The position a lineup slot itself names; null for a flex, which takes several. */
function slotPosition(slot: string): Position | null {
  return Position_VALUES.find((position) => position === slot) ?? null;
}

function thousands(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

function gainWords(market: MarketView): string {
  const gain = market.gain;
  if (market.unit === "dollars") {
    const amount = `$${Math.abs(Math.round(gain))}`;
    return gain >= 0 ? `${amount} under the market's prices` : `${amount} over the market's prices`;
  }
  const count = Math.abs(Math.round(gain));
  if (count === 0) return "as early as usual";
  return `${count} ${count === 1 ? "spot" : "spots"} ${gain > 0 ? "later" : "earlier"} than usual`;
}

function pickWords(pick: MarketPick, unit: MarketView["unit"]): string {
  if (unit === "dollars" && pick.paid !== null && pick.expectedPrice !== null) {
    return `$${pick.paid} paid, about $${Math.round(pick.expectedPrice)} expected`;
  }
  const at = pick.pickNo === null ? "" : `pick ${pick.pickNo}, `;
  return `${at}usually ${Math.round(pick.adp)}`;
}

function marketPick(
  what: string,
  market: MarketView | null,
  pick: MarketPick | null,
  find: Finder,
): ReportPick | null {
  if (market === null || pick === null) return null;
  const player = find(pick.playerName, pick.position);
  return { what, player, words: pickWords(pick, market.unit) };
}

/** We don't rate individual defenders, so a defender spot says nothing about a team. */
const rated = (slot: TeamReport["lineup"][number]): boolean => !DEFENDER_SLOTS.includes(slot.slot);

function lineupRows(team: TeamReport, teams: number, find: Finder): ReportSlotRow[] {
  return team.lineup.filter(rated).map((slot) => {
    const bench = slot.slot === "BN";
    const strong = team.strengths.includes(slot.label);
    const weak = team.weakSpots.includes(slot.label);
    return {
      key: slot.label,
      label: slotLabel(slot.slot, slot.label),
      who:
        bench || slot.playerName === null ? null : find(slot.playerName, slotPosition(slot.slot)),
      spot: slotPosition(slot.slot),
      open: !bench && slot.playerName === null,
      player: bench ? "Backups over waiver pickups" : (slot.playerName ?? "Waiver pickup"),
      points: bench
        ? `+${Math.round(slot.points)} a season`
        : `${slot.points.toFixed(1)} a\u00a0week`,
      rank: `${ordinal(slot.leagueRank)} of ${teams}`,
      tone: strong ? "strong" : weak ? "weak" : null,
    };
  });
}

/** The names of this team's drafted defenders, as the draft has them. */
function defendersOf(snapshot: DraftSnapshot | null, managerId: string): ReadonlySet<string> {
  const entries = snapshot?.teams.find((team) => team.managerId === managerId)?.entries ?? [];
  return new Set(
    entries
      .filter(({ player }) => DEFENDER_SLOTS.includes(player.position ?? ""))
      .map(({ player }) => player.name),
  );
}

/** What the grade leaves out: a league's defender spots, said once, and the players who
 * have no projection. */
function missingLine(
  team: TeamReport,
  defenders: ReadonlySet<string>,
  mine: boolean,
): string | null {
  const spots = team.lineup.filter((slot) => !rated(slot)).length;
  const whose = mine ? "Your" : "Their";
  const said: string[] = [];
  if (spots === 1) said.push(`${whose} defender isn't rated and doesn't count in this grade.`);
  if (spots > 1) {
    said.push(`${whose} ${spots} defenders aren't rated and don't count in this grade.`);
  }
  const names = team.withoutProjection.filter((name) => !defenders.has(name));
  if (names.length > 0) {
    said.push(`No projection for ${names.join(", ")}: counted as waiver pickups.`);
  }
  return said.length === 0 ? null : said.join(" ");
}

function teamRow(
  team: TeamReport,
  teams: number,
  mySlot: number | null,
  snapshot: DraftSnapshot | null,
): ReportTeamRow {
  const find = finderFor(snapshot, team.managerId);
  const market = team.market;
  const finish =
    team.finishBest === team.finishWorst
      ? ordinal(team.finishBest)
      : `${ordinal(team.finishBest)}–${ordinal(team.finishWorst)}`;
  return {
    key: team.managerId,
    rank: team.powerRank,
    name: team.name,
    mine: mySlot !== null && team.slot === mySlot,
    grade: team.grade,
    gradeTone: gradeTone(team.grade),
    winRate: percent(team.winRate),
    playoffs: team.playoffs === null ? null : percent(team.playoffs),
    title: team.title === null ? null : percent(team.title),
    points: thousands(team.points),
    pointsRange: `${thousands(team.pointsLow)}–${thousands(team.pointsHigh)}`,
    finish,
    market:
      market === null ? null : `${gainWords(market)} (${ordinal(market.leagueRank)} of ${teams})`,
    bestValue: marketPick("Best value", market, market?.bestValue ?? null, find),
    reach: marketPick("Biggest reach", market, market?.biggestReach ?? null, find),
    lineup: lineupRows(team, teams, find),
    missing: missingLine(
      team,
      defendersOf(snapshot, team.managerId),
      mySlot !== null && team.slot === mySlot,
    ),
  };
}

/**
 * The grade is worked out on the same projections the pick advice maximizes, so a
 * team that followed the advice grades well on paper. Measured on 600 real test drafts
 * of 2025 and 2026 (the advice replayed in one seat, everyone else as they really drafted;
 * /mnt/project-files/draft-report/grade-spread.md): the advice's team got A- or better
 * 74-89% of the time, against 13% of all teams; it made the playoffs 62-68% of the time
 * against 51-52% for real managers; its odds read about 9 points high in 2025 and right
 * in 2026.
 */
export const GENEROUS =
  "Followed the pick advice? Read this grade as generous: it uses the same projections the advice picks by. In real 2025 and 2026 drafts, teams following the advice graded A- or better 74-89% of the time (about 13% of all teams did) and made the playoffs 62-68% of the time (51-52% for the rest): in 2025 about 9 points less often than their odds said, in 2026 about as often.";

/** The same for a guillotine league, which has no playoffs. */
export const GENEROUS_GUILLOTINE =
  "Followed the pick advice? Read this grade as generous: it uses the same projections the advice picks by. In real 2025 and 2026 drafts, teams following the advice graded A- or better 74-89% of the time (about 13% of all teams did).";

function headline(mine: ReportTeamRow | null, teams: number): string | null {
  if (mine === null) return null;
  // The grade is on its badge and the playoff odds are a figure below: only the rank is new.
  return `${ordinal(mine.rank)} of ${teams} in the power ranking`;
}

/** The playoff rounds' lengths in words, or null for one week a round. */
function roundWords(weeks: readonly number[]): string | null {
  if (weeks.every((w) => w === 1)) return null;
  const last = weeks.length - 1;
  if (weeks.every((w) => w === 2)) return "two-week playoff rounds";
  if (weeks.slice(0, last).every((w) => w === 1) && weeks[last] === 2) return "a two-week final";
  return `playoff rounds of ${weeks.join(", ")} weeks`;
}

/** How the season the odds come from runs, and whether it is the league's own. */
export function seasonNote(report: DraftReport): string | null {
  if (report.playoffTeams === null) return null;
  const base = `${report.regularWeeks} regular-season weeks and ${report.playoffTeams} playoff teams`;
  // A server older than this client sends none of these: they read as absent.
  const divisions = report.divisions > 0 ? "division winners seeded first" : null;
  if (!report.leagueSettings) {
    const assumed = ["one week a round", divisions].filter((part) => part !== null);
    return `Assumes ${base}, ${assumed.join(", ")} (no playoff settings from the league).`;
  }
  const extras = [
    roundWords(report.roundWeeks ?? []),
    report.reseed ? "re-seeded after each round" : null,
    report.medianGame ? "a game against the league median every week" : null,
    divisions,
  ].filter((part): part is string => part !== null);
  return `Uses your league's season: ${base}${extras.length ? `, ${extras.join(", ")}` : ""}.`;
}

/** How the grades work where the lowest score goes out each week. */
function howGuillotine(report: DraftReport, hasTeam: boolean): string[] {
  return [
    ...(hasTeam ? [GENEROUS_GUILLOTINE] : []),
    "The lowest score goes out each week. This report doesn't say who lasts: it compares the teams by the points they should score.",
    `Grades come from ${report.seasons.toLocaleString("en-US")} simulated seasons on the same projections the pick advice uses, so a team that followed the advice will tend to grade well. "Usual" is where the market takes a player on average, without our numbers.`,
    "Preseason projections miss a lot: most of a season is still luck, injuries and waiver moves. Treat one step between two grades as a lean, not a verdict.",
  ];
}

function how(served: ServedReport, hasTeam: boolean): string[] {
  const report = served.report;
  if (report.guillotine) return howGuillotine(report, hasTeam);
  const out = [
    ...(hasTeam ? [GENEROUS] : []),
    `Grades and odds come from ${report.seasons.toLocaleString("en-US")} simulated seasons on the same projections the pick advice uses, so a team that followed the advice will tend to grade well. "Usual" is where the market takes a player on average, without our numbers.`,
    "Preseason projections miss a lot: on real 2025 and 2026 drafts these odds were right on average, but most of a season is still luck, injuries and waiver moves. Treat a 10-point gap in playoff odds as a lean, not a verdict.",
  ];
  const season = seasonNote(report);
  if (season !== null) out.push(season);
  return out;
}

function notes(served: ServedReport): string[] {
  const out: string[] = [];
  const standsIn = served.projections.standsInFor;
  if (standsIn !== null && standsIn !== undefined) {
    const used = `${served.projections.season ?? "last season"}'s`;
    out.push(
      served.projections.unread
        ? `The ${standsIn} projections couldn't be read, so this uses ${used} for now.`
        : `There are no ${standsIn} projections yet, so this uses ${used}.`,
    );
  }
  const unapplied = unappliedNote(served.projections.rulesNotApplied);
  if (unapplied !== null) out.push(unapplied);
  return out;
}

type Swings = Pick<ReportView, "steals" | "reaches" | "swingNote">;

function swings(
  report: DraftReport,
  rows: readonly ReportTeamRow[],
  snapshot: DraftSnapshot | null,
): Swings {
  const auction = report.draftType === "auction";
  const unit = auction ? "dollars" : "picks";
  const listed = (picks: DraftReport["steals"]): ReportSwing[] =>
    // A server older than this client sends neither list.
    (picks ?? []).map((pick) => {
      const row = rows.find((team) => team.key === pick.managerId);
      const player = finderFor(snapshot, pick.managerId)(pick.playerName, pick.position);
      return {
        key: `${pick.managerId}:${pick.pickNo ?? pick.playerName}`,
        player,
        team: row?.name ?? "",
        mine: row?.mine ?? false,
        words: pickWords(pick, unit),
        copied: auction ? `$${pick.paid ?? 0} paid` : `pick ${pick.pickNo ?? "?"}`,
      };
    });
  const against = auction ? "what he usually costs" : "where he usually goes";
  return {
    steals: listed(report.steals),
    reaches: listed(report.reaches),
    swingNote: `Against ${against}. It says nothing about how good he will be.`,
  };
}

function swingLines(title: string, rows: readonly ReportSwing[]): string[] {
  if (rows.length === 0) return [];
  const lines = rows.map((r, i) => `${i + 1}. ${r.player.name} (${r.team}): ${r.copied}`);
  return ["", title, ...lines];
}

function shareText(
  rows: readonly ReportTeamRow[],
  served: ServedReport,
  { steals, reaches }: Swings,
): string {
  const { guillotine } = served.report;
  const playoffs = served.report.playoffTeams !== null;
  const lines = rows.map((row) => {
    if (guillotine) {
      return `${row.rank}. ${row.name}: ${row.grade} (beats ${row.winRate} of the league in a week)`;
    }
    const odds = playoffs ? `, playoffs ${row.playoffs ?? "–"}, title ${row.title ?? "–"}` : "";
    return `${row.rank}. ${row.name}: ${row.grade} (wins ${row.winRate} of weekly matchups${odds})`;
  });
  const extra = [...swingLines("Steals", steals), ...swingLines("Reaches", reaches)];
  return ["Draft report (Handcuff)", ...lines, ...extra].join("\n");
}

/** A dynasty league's season, the one year its grades are for; else null. */
function onlySeason(state: DraftState): string | null {
  const context = state.live?.snapshot.context;
  return context?.leagueKind === "dynasty" ? context.season : null;
}

const numbered = (id: string | null) => ({ espnLeague: String(id) });

/** Whether the draft is a league's, and which ESPN league the followed feed is a draft of. */
function leagueOf(context: { draftId: string; leagueId?: string | null } | undefined) {
  const id = context?.leagueId ?? null;
  const espn = context !== undefined && ESPN_FEED_ID.test(context.draftId);
  return { inLeague: id !== null, ...(espn && /^\d{1,20}$/.test(id ?? "") ? numbered(id) : {}) };
}

/** The report tab, or null while the draft is on (there is no tab then). */
export function reportView(state: DraftState, slot: number | null): ReportView | null {
  // A rookie draft isn't graded: no tab (#1577).
  const context = state.live?.snapshot.context;
  return context !== undefined && rookieDraft(context) ? null : gradedView(state, slot);
}

/** Who nobody took, and the draft's season for their byes. */
function stillFree(
  report: DraftReport,
  own: TeamReport | undefined,
  snapshot: DraftSnapshot | null,
): Pick<ReportView, "left" | "season"> {
  return { left: leftRows(report, own), season: snapshot?.context.season ?? "" };
}

function gradedView(state: DraftState, slot: number | null): ReportView | null {
  const served = state.draftReport;
  if (served === null) {
    const over = isOver(state.live?.snapshot ?? null, state.live?.feed);
    if (state.noDraftReport !== null && over) {
      return empty("none", `No draft report: ${state.noDraftReport}.`);
    }
    return over ? empty("waiting", WAITING) : null;
  }
  const report = served.report;
  // Absent from a server older than this client, which reads as a league as usual.
  const { guillotine } = report;
  const teams = report.teams.length;
  const snapshot = state.live?.snapshot ?? null;
  const rows = report.teams.map((team) => teamRow(team, teams, slot, snapshot));
  const mine = rows.find((row) => row.mine) ?? null;
  const own = report.teams.find((team) => slot !== null && team.slot === slot);
  const league = swings(report, rows, snapshot);
  return {
    status: "ready",
    key: `${report.draftId}:${report.engineVersion}`,
    message: null,
    rows,
    mine,
    ...leagueOf(state.live?.snapshot.context),
    ...stillFree(report, own, snapshot),
    gradeCard: own === undefined ? null : { team: own, teams, draftId: report.draftId },
    spent: spentView(snapshot, slot),
    guillotine,
    weeks: report.regularWeeks,
    headline: headline(mine, teams),
    onlySeason: onlySeason(state),
    notes: notes(served),
    how: how(served, mine !== null),
    ...league,
    ...(served.picksFrom === undefined ? {} : { picksFrom: served.picksFrom }),
    shareText: shareText(rows, served, league),
  };
}

function empty(status: "waiting" | "none", message: string): ReportView {
  return {
    status,
    key: status,
    message,
    rows: [],
    mine: null,
    left: [],
    season: "",
    steals: [],
    reaches: [],
    swingNote: "",
    guillotine: false,
    weeks: 0,
    inLeague: false,
    gradeCard: null,
    headline: null,
    onlySeason: null,
    notes: [],
    how: [],
    shareText: "",
  };
}

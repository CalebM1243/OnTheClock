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
  ServedReport,
  TeamReport,
} from "./api.gen";
import { ordinal, percent, slotName } from "./format";
import type { DraftState } from "./state";
import { unappliedNote } from "./unapplied";

export type GradeTone = "a" | "b" | "c" | "d";

export interface ReportSlotRow {
  readonly key: string;
  readonly label: string;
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
  readonly strengths: readonly string[];
  readonly weakSpots: readonly string[];
  readonly market: string | null;
  readonly bestValue: string | null;
  readonly reach: string | null;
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
  /** One line about the person's team, for the top of the tab. */
  readonly headline: string | null;
  /** Under the person's own team: why its grade runs generous when they followed
   * the advice (measured on real drafts, see GENEROUS). */
  readonly caveat: string | null;
  readonly notes: readonly string[];
  /** The power ranking as plain text, for the person to copy and share. */
  readonly shareText: string;
}

const WAITING = "The draft is over. Working out the draft report…";

function isOver(snapshot: DraftSnapshot | null, feed: string | undefined): boolean {
  return feed === "finished" || snapshot?.status === "complete";
}

export function gradeTone(grade: string): GradeTone {
  const letter = grade.charAt(0);
  if (letter === "A") return "a";
  if (letter === "B") return "b";
  if (letter === "C") return "c";
  return "d";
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

function labelFor(team: TeamReport, label: string): string {
  const slot = team.lineup.find((one) => one.label === label);
  return slot === undefined ? label : slotLabel(slot.slot, slot.label);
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
  const word = count === 1 ? "pick" : "picks";
  return gain >= 0 ? `${count} ${word} of value vs ADP` : `${count} ${word} of reaches vs ADP`;
}

function pickWords(pick: MarketPick, unit: MarketView["unit"]): string {
  if (unit === "dollars" && pick.paid !== null && pick.expectedPrice !== null) {
    return `${pick.playerName}: $${pick.paid} paid, about $${Math.round(pick.expectedPrice)} expected`;
  }
  const at = pick.pickNo === null ? "" : `pick ${pick.pickNo}, `;
  return `${pick.playerName} (${at}ADP ${Math.round(pick.adp)})`;
}

function marketPick(
  what: string,
  market: MarketView | null,
  pick: MarketPick | null,
): string | null {
  return market === null || pick === null ? null : `${what}: ${pickWords(pick, market.unit)}`;
}

function lineupRows(team: TeamReport, teams: number): ReportSlotRow[] {
  return team.lineup.map((slot) => {
    const bench = slot.slot === "BN";
    const strong = team.strengths.includes(slot.label);
    const weak = team.weakSpots.includes(slot.label);
    return {
      key: slot.label,
      label: slotLabel(slot.slot, slot.label),
      player: bench ? "Backups over waiver pickups" : (slot.playerName ?? "Waiver pickup"),
      points: bench ? `+${Math.round(slot.points)} pts/season` : `${slot.points.toFixed(1)} pts/wk`,
      rank: `${ordinal(slot.leagueRank)} of ${teams}`,
      tone: strong ? "strong" : weak ? "weak" : null,
    };
  });
}

function teamRow(team: TeamReport, teams: number, mySlot: number | null): ReportTeamRow {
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
    strengths: team.strengths.map((label) => labelFor(team, label)),
    weakSpots: team.weakSpots.map((label) => labelFor(team, label)),
    market:
      market === null ? null : `${gainWords(market)} (${ordinal(market.leagueRank)} of ${teams})`,
    bestValue: marketPick("Best value", market, market?.bestValue ?? null),
    reach: marketPick("Biggest reach", market, market?.biggestReach ?? null),
    lineup: lineupRows(team, teams),
    missing:
      team.withoutProjection.length === 0
        ? null
        : `No projection for ${team.withoutProjection.join(", ")}: counted as waiver pickups.`,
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

/** How the grades work. */
function how(report: DraftReport): string[] {
  if (report.guillotine) {
    return [
      "The lowest score goes out each week. This report doesn't say who lasts: it compares the teams by the points they should score.",
      `Grades come from ${report.seasons.toLocaleString("en-US")} simulated seasons on the same projections the pick advice uses, so a team that followed the advice will tend to grade well. "Vs ADP" is the market's view of the same picks, without our numbers.`,
      "Preseason projections miss a lot: most of a season is still luck, injuries and waiver moves. Treat one step between two grades as a lean, not a verdict.",
    ];
  }
  const out = [
    `Grades and odds come from ${report.seasons.toLocaleString("en-US")} simulated seasons on the same projections the pick advice uses, so a team that followed the advice will tend to grade well. "Vs ADP" is the market's view of the same picks, without our numbers.`,
    "Preseason projections miss a lot: on real 2025 and 2026 drafts these odds were right on average, but most of a season is still luck, injuries and waiver moves. Treat a 10-point gap in playoff odds as a lean, not a verdict.",
  ];
  const season = seasonNote(report);
  if (season !== null) out.push(season);
  return out;
}

function notes(served: ServedReport): string[] {
  const out = how(served.report);
  const standsIn = served.projections.standsInFor;
  if (standsIn !== null && standsIn !== undefined) {
    const used = `${served.projections.season ?? "last season"}'s`;
    out.push(
      served.projections.unread
        ? `The ${standsIn} projections could not be read, so this uses ${used} for now.`
        : `There are no ${standsIn} projections yet, so this uses ${used}.`,
    );
  }
  const unapplied = unappliedNote(served.projections.rulesNotApplied);
  if (unapplied !== null) out.push(unapplied);
  return out;
}

function shareText(rows: readonly ReportTeamRow[], served: ServedReport): string {
  const { guillotine } = served.report;
  const playoffs = served.report.playoffTeams !== null;
  const lines = rows.map((row) => {
    if (guillotine) {
      return `${row.rank}. ${row.name}: ${row.grade} (beats ${row.winRate} of the league in a week)`;
    }
    const odds = playoffs ? `, playoffs ${row.playoffs ?? "–"}, title ${row.title ?? "–"}` : "";
    return `${row.rank}. ${row.name}: ${row.grade} (wins ${row.winRate} of weekly matchups${odds})`;
  });
  return ["Draft report (Handcuff)", ...lines].join("\n");
}

/** The report tab, or null while the draft is on (there is no tab then). */
export function reportView(state: DraftState, slot: number | null): ReportView | null {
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
  const rows = report.teams.map((team) => teamRow(team, teams, slot));
  const mine = rows.find((row) => row.mine) ?? null;
  return {
    status: "ready",
    key: `${report.draftId}:${report.engineVersion}`,
    message: null,
    rows,
    mine,
    guillotine,
    weeks: report.regularWeeks,
    headline: headline(mine, teams),
    caveat: mine === null ? null : guillotine ? GENEROUS_GUILLOTINE : GENEROUS,
    notes: notes(served),
    shareText: shareText(rows, served),
  };
}

function empty(status: "waiting" | "none", message: string): ReportView {
  return {
    status,
    key: status,
    message,
    rows: [],
    mine: null,
    guillotine: false,
    weeks: 0,
    headline: null,
    caveat: null,
    notes: [],
    shareText: "",
  };
}

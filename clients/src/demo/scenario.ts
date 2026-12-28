/**
 * A made-up draft for the demo page and the tests: a 12-team snake draft with real
 * player names and invented numbers. Nothing here comes from a server or from any
 * projection source; it only has the server's shapes (it is typed against them).
 */
import type { BlockNews } from "../core/auction-block";
import type {
  AvailabilityReport,
  DraftPick,
  DraftSnapshot,
  LikelyPick,
  Manager,
  Option,
  OptionFinding,
  Position,
  RosterSlot,
  ServedAdvice,
  SlotStrength,
  TeamReport,
  TeamState,
  UpcomingPickOutlook,
} from "../core/api.gen";
import type {
  AdviceMessage,
  AvailabilityMessage,
  ChannelMessage,
  LiveMessage,
  NewsFlag,
  NewsMessage,
  ReportMessage,
} from "../core/messages";

interface DemoPlayer {
  readonly id: string;
  readonly name: string;
  readonly position: Position;
  readonly team: string;
  readonly adp: number;
  readonly points: number;
}

// name, position, NFL team, invented projected points. ADP is the list order.
const POOL: readonly (readonly [string, Position, string, number])[] = [
  ["Ja'Marr Chase", "WR", "CIN", 312],
  ["Bijan Robinson", "RB", "ATL", 305],
  ["Justin Jefferson", "WR", "MIN", 298],
  ["Jahmyr Gibbs", "RB", "DET", 296],
  ["CeeDee Lamb", "WR", "DAL", 290],
  ["Saquon Barkley", "RB", "PHI", 288],
  ["Puka Nacua", "WR", "LAR", 284],
  ["Amon-Ra St. Brown", "WR", "DET", 280],
  ["Christian McCaffrey", "RB", "SF", 279],
  ["Malik Nabers", "WR", "NYG", 276],
  ["De'Von Achane", "RB", "MIA", 272],
  ["Nico Collins", "WR", "HOU", 268],
  ["Ashton Jeanty", "RB", "LV", 266],
  ["Brian Thomas Jr.", "WR", "JAX", 262],
  ["Derrick Henry", "RB", "BAL", 260],
  ["Drake London", "WR", "ATL", 257],
  ["Jonathan Taylor", "RB", "IND", 255],
  ["A.J. Brown", "WR", "PHI", 252],
  ["Josh Jacobs", "RB", "GB", 250],
  ["Brock Bowers", "TE", "LV", 236],
  ["Josh Allen", "QB", "BUF", 392],
  ["Ladd McConkey", "WR", "LAC", 246],
  ["Bucky Irving", "RB", "TB", 244],
  ["Lamar Jackson", "QB", "BAL", 388],
  ["Tyreek Hill", "WR", "MIA", 240],
  ["Chase Brown", "RB", "CIN", 238],
  ["Garrett Wilson", "WR", "NYJ", 236],
  ["Jaxon Smith-Njigba", "WR", "SEA", 234],
  ["Kenneth Walker III", "RB", "SEA", 230],
  ["Jalen Hurts", "QB", "PHI", 372],
  ["Trey McBride", "TE", "ARI", 214],
  ["Kyren Williams", "RB", "LAR", 228],
  ["Breece Hall", "RB", "NYJ", 224],
  ["Tee Higgins", "WR", "CIN", 229],
  ["James Cook", "RB", "BUF", 221],
  ["Jayden Daniels", "QB", "WAS", 368],
  ["DJ Moore", "WR", "CHI", 220],
  ["Mike Evans", "WR", "TB", 218],
  ["Alvin Kamara", "RB", "NO", 212],
  ["George Kittle", "TE", "SF", 196],
  ["Sam LaPorta", "TE", "DET", 182],
  ["Joe Burrow", "QB", "CIN", 356],
  ["Jaylen Waddle", "WR", "MIA", 208],
  ["Aaron Jones", "RB", "MIN", 204],
  ["Davante Adams", "WR", "LAR", 206],
  ["Omarion Hampton", "RB", "LAC", 202],
  ["DK Metcalf", "WR", "PIT", 204],
  ["Courtland Sutton", "WR", "DEN", 200],
  ["James Conner", "RB", "ARI", 198],
  ["Patrick Mahomes", "QB", "KC", 340],
  ["Zay Flowers", "WR", "BAL", 196],
  ["TreVeyon Henderson", "RB", "NE", 192],
  ["Terry McLaurin", "WR", "WAS", 195],
  ["T.J. Hockenson", "TE", "MIN", 168],
  ["David Montgomery", "RB", "DET", 188],
  ["DeVonta Smith", "WR", "PHI", 190],
  ["Baker Mayfield", "QB", "TB", 332],
  ["Xavier Worthy", "WR", "KC", 186],
  ["D'Andre Swift", "RB", "CHI", 184],
  ["Mark Andrews", "TE", "BAL", 160],
];

export const DEMO_PLAYERS: readonly DemoPlayer[] = POOL.map(
  ([name, position, team, points], i) => ({
    id: `sleeper:${9000 + i}`,
    name,
    position,
    team,
    adp: i + 1,
    points,
  }),
);

const TEAM_NAMES = [
  "Hail Marys",
  "Gridiron Gurus",
  "Sunday Scaries",
  "Fourth and Long",
  "Red Zone Regulars",
  "The Audibles",
  "Your Team",
  "Blitz Brigade",
  "Screen Pass Society",
  "Two Minute Drill",
  "Pocket Presence",
  "End Zone Dancers",
];

export const DEMO_DRAFT_ID = "1000000000000000001";
export const DEMO_TEAMS = 12;
const ROUNDS = 15;
const LINEUP: Readonly<Partial<Record<RosterSlot, number>>> = {
  QB: 1,
  RB: 2,
  WR: 2,
  TE: 1,
  FLEX: 2,
  K: 1,
  DEF: 1,
  BN: 5,
};
const REPLACEMENT: Readonly<Record<string, number>> = { QB: 318, RB: 172, WR: 176, TE: 150 };

function slotOf(pickNo: number): { round: number; roundPick: number; slot: number } {
  const round = Math.ceil(pickNo / DEMO_TEAMS);
  const roundPick = pickNo - (round - 1) * DEMO_TEAMS;
  return { round, roundPick, slot: round % 2 === 1 ? roundPick : DEMO_TEAMS + 1 - roundPick };
}

function manager(slot: number): Manager {
  return {
    platformId: `m${slot}`,
    userId: null,
    hasAccount: null,
    displayName: null,
    teamName: TEAM_NAMES[slot - 1] ?? null,
    draftSlot: slot,
    division: null,
  };
}

/** The next pick number of the team in `slot` after `picksMade` picks. */
function nextPickOf(slot: number, picksMade: number, skip = 0): number | null {
  let found = 0;
  for (let pickNo = picksMade + 1; pickNo <= DEMO_TEAMS * ROUNDS; pickNo += 1) {
    if (slotOf(pickNo).slot === slot) {
      if (found === skip) return pickNo;
      found += 1;
    }
  }
  return null;
}

/** Made-up research findings, the same for the demo's two best options. They say
 * nothing about the real players; they only show what findings look like. */
const DEMO_FINDINGS: OptionFinding[] = [
  {
    criterion: "usage_role",
    summary: "Demo finding: research would say here how his role is expected to change.",
    confidence: 0.7,
    pointsChange: 0.04,
    games: null,
    links: ["https://example.com/demo-source"],
  },
  {
    criterion: "injury_risk",
    summary: "Demo finding: research would say here what injuries could cost him.",
    confidence: 0.6,
    pointsChange: 0,
    games: 15.5,
    links: [],
  },
];

export interface DemoOptions {
  /** Picks already made (players go in list order). */
  readonly picksMade: number;
  /** The person's column on the board. */
  readonly slot: number;
  /** When the last pick was seen, for the clock. */
  readonly lastPickAt: string;
  readonly version?: number;
}

export function demoSnapshot(options: DemoOptions): DraftSnapshot {
  const { picksMade } = options;
  const picks: DraftPick[] = DEMO_PLAYERS.slice(0, picksMade).map((player, index) => {
    const pickNo = index + 1;
    const at = slotOf(pickNo);
    return {
      platform: "sleeper",
      draftId: DEMO_DRAFT_ID,
      pickNo,
      round: at.round,
      roundPick: at.roundPick,
      draftSlot: at.slot,
      manager: manager(at.slot),
      player: {
        platformId: player.id.replace("sleeper:", ""),
        playerKey: player.id,
        name: player.name,
        position: player.position,
        nflTeam: player.team,
      },
      isKeeper: false,
      auctionAmount: null,
      pickedByUserId: null,
      accountRecorded: null,
      observedAt: options.lastPickAt,
      // Sleeper times only its latest pick.
      pickedAt: pickNo === picksMade ? options.lastPickAt : null,
    };
  });
  const teams = Array.from({ length: DEMO_TEAMS }, (_, i) => demoTeam(i + 1, picks));
  const upNo = picksMade + 1;
  const up = slotOf(upNo);
  return {
    version: options.version ?? picksMade,
    status: "drafting",
    stale: false,
    picks,
    teams,
    onTheClock: {
      pickNo: upNo,
      round: up.round,
      roundPick: up.roundPick,
      slot: up.slot,
      managerId: `m${up.slot}`,
      originalManagerId: `m${up.slot}`,
    },
    turns: Array.from({ length: DEMO_TEAMS }, (_, i) => {
      const next = nextPickOf(i + 1, picksMade);
      return {
        managerId: `m${i + 1}`,
        nextPickNo: next,
        picksBefore: next === null ? null : next - upNo,
      };
    }),
    picksMade,
    picksLeft: DEMO_TEAMS * ROUNDS - picksMade,
    anomalies: [],
    context: demoContext(),
  };
}

/** One team's roster after `picks`: what it holds and which slots are still open. */
function demoTeam(slot: number, picks: readonly DraftPick[]): TeamState {
  const mine = picks.filter((pick) => pick.draftSlot === slot);
  const counts: Partial<Record<Position, number>> = {};
  for (const pick of mine) {
    const position = pick.player.position;
    if (position !== null) counts[position] = (counts[position] ?? 0) + 1;
  }
  const open: Partial<Record<RosterSlot, number>> = { ...LINEUP };
  let flex = 0;
  for (const position of ["QB", "RB", "WR", "TE"] as const) {
    const have = counts[position] ?? 0;
    const starters = LINEUP[position] ?? 0;
    open[position] = Math.max(0, starters - have);
    if (position !== "QB") flex += Math.max(0, have - starters);
  }
  open.FLEX = Math.max(0, (LINEUP.FLEX ?? 0) - flex);
  const stillOpen = Object.fromEntries(Object.entries(open).filter(([, count]) => count > 0));
  return {
    managerId: `m${slot}`,
    entries: mine.map((pick) => ({
      player: pick.player,
      pickNo: pick.pickNo,
      isKeeper: false,
      auctionAmount: null,
    })),
    positionCounts: counts,
    openSlots: stillOpen,
    openStarters: Object.entries(stillOpen).reduce(
      (sum, [k, n]) => sum + (k === "BN" ? 0 : (n ?? 0)),
      0,
    ),
    rosterSpotsLeft: ROUNDS - mine.length,
    budgetSpent: null,
    budgetLeft: null,
    maxBid: null,
  };
}

/** The demo league's settings, as the server reads a Sleeper league. */
function demoContext(): DraftSnapshot["context"] {
  const slotToManagerId: Record<string, string> = {};
  for (let slot = 1; slot <= DEMO_TEAMS; slot += 1) slotToManagerId[String(slot)] = `m${slot}`;
  return {
    platform: "sleeper",
    draftId: DEMO_DRAFT_ID,
    leagueId: "1000000000000000002",
    leagueName: "Demo League",
    season: "2027",
    leagueKind: "redraft",
    bestBall: false,
    status: "drafting",
    settings: {
      draftType: "snake",
      teams: DEMO_TEAMS,
      rounds: ROUNDS,
      pickTimerSeconds: 90,
      reversalRound: 0,
      auctionBudget: null,
      nominationTimerSeconds: null,
      playerPool: "all",
    },
    managers: Array.from({ length: DEMO_TEAMS }, (_, i) => manager(i + 1)),
    slotToManagerId,
    tradedPicks: [],
    roster: { slots: LINEUP, reserveSlots: 0, positionLimits: {} },
    scoring: {
      raw: {},
      pointsPerReception: 0.5,
      passingTdPoints: 4,
      teReceptionBonus: 0,
      platformLabel: "half_ppr",
    },
    keepers: [],
    startTime: null,
    seasonSettings: {
      regularWeeks: 14,
      playoffTeams: 6,
      roundWeeks: [],
      reseed: false,
      medianGame: false,
    },
  };
}

/** A smooth stand-in for "chance he is still there at pick `at`". */
function chanceThere(adp: number, at: number | null): number {
  if (at === null) return 1;
  const x = (adp - at + 2.5) / 3.2;
  return Math.round((1 / (1 + Math.exp(-x))) * 1000) / 1000;
}

/** The other teams' picks the report names (`from` up to, not at, `until`), as the server
 * does: those before this team's next turn; on its turn, those before the turn after, and
 * after two turns in a row those before the one after both (`after`, else null). */
function picksToName(
  { picksMade, slot }: DemoOptions,
  next: number | null,
  following: number | null,
): { from: number; until: number; after: number | null } {
  const none = { from: 0, until: 0, after: null };
  if (next === null) return none;
  if (next !== picksMade + 1) return { from: picksMade + 1, until: next, after: null };
  if (following === null) return none;
  if (following > next + 1) return { from: next + 1, until: following, after: null };
  const after = nextPickOf(slot, picksMade, 2);
  return after === null ? none : { from: following + 1, until: after, after };
}

export function demoReport(options: DemoOptions): AvailabilityReport {
  const { picksMade, slot } = options;
  const next = nextPickOf(slot, picksMade);
  const following = nextPickOf(slot, picksMade, 1);
  const onTheClock = next === picksMade + 1;
  const left = DEMO_PLAYERS.slice(picksMade);
  const likely: LikelyPick[] = onTheClock
    ? []
    : left.slice(0, 3).map((player, i) => ({
        playerId: player.id,
        name: player.name,
        position: player.position,
        nflTeam: player.team,
        probability: [0.31, 0.22, 0.14][i] ?? 0.1,
      }));
  const { from, until, after } = picksToName(options, next, following);
  const upcomingPicks: UpcomingPickOutlook[] = Array.from({ length: until - from }, (_, i) => {
    const pickNo = from + i;
    const at = slotOf(pickNo);
    return {
      pickNo,
      managerId: `m${at.slot}`,
      teamSlot: at.slot,
      likely: left.slice(i, i + 3).map((player, j) => ({
        playerId: player.id,
        name: player.name,
        position: player.position,
        nflTeam: player.team,
        probability: [0.34, 0.21, 0.12][j] ?? 0.1,
      })),
    };
  });
  return {
    draftId: DEMO_DRAFT_ID,
    engineVersion: options.version ?? picksMade,
    managerId: `m${slot}`,
    modelName: "demo",
    adpKey: "2027/half_ppr",
    roomListUsed: false,
    runs: 3000,
    onTheClock,
    nextPickNo: next,
    followingPickNo: following,
    picksBeforeNext: next === null ? 0 : next - picksMade - 1,
    picksBeforeFollowing: following === null ? null : following - picksMade - 2,
    afterPickNo: after,
    picksBeforeAfter: after === null ? null : after - picksMade - 3,
    players: left.map((player) => ({
      playerId: player.id,
      name: player.name,
      position: player.position,
      nflTeam: player.team,
      adp: player.adp + 0.4,
      pNext: onTheClock ? 1 : chanceThere(player.adp, next),
      pFollowing: following === null ? null : chanceThere(player.adp, following),
      pAfter: null,
    })),
    opponents: Array.from({ length: DEMO_TEAMS }, (_, i) => i + 1)
      .filter((s) => s !== slot)
      .map((s) => ({
        managerId: `m${s}`,
        picksBeforeNext: s % 3,
        styleProbabilities: [0.5, 0.5],
        autopickProbability: s === 9 ? 0.86 : 0.04,
        presence: "auto" as const,
      })),
    currentPickLikely: likely,
    upcomingPicks,
    unknownPlayersDrafted: 0,
    playersFromList: 0,
    positionLimits: {},
    oddsCorrected: true,
    marksWaiting: false,
    history: DEMO_HISTORY,
  };
}

/** Two leaguemates the demo league has seen before. */
const DEMO_HISTORY: AvailabilityReport["history"] = {
  managersTotal: DEMO_TEAMS,
  managersMatched: 2,
  draftsUsed: 2,
  otherLeagueDrafts: 0,
  seasons: ["2026", "2025"],
  notes: [],
  managers: [
    {
      managerId: "m3",
      matched: true,
      draftsUsed: 2,
      picksUsed: 30,
      weight: 0.45,
      styleProbabilities: [],
      habits: ["Takes a QB early: 2 of 2 past drafts", "Starts WR-heavy: 1 of 2 past drafts"],
    },
    {
      managerId: "m9",
      matched: true,
      draftsUsed: 1,
      picksUsed: 15,
      weight: 0.3,
      styleProbabilities: [],
      habits: ["Reaches for players: 1 of 1 past draft"],
    },
  ],
};

/** Where the demo's numbers come from: made up, with research on two players. */
const DEMO_PROJECTIONS: ServedAdvice["projections"] = {
  season: "2027",
  source: "demo",
  asOf: null,
  players: 0,
  rulesNotApplied: {},
  standardStatsUnpaid: [],
  standsInFor: null,
  unread: false,
  daysOld: null,
  readAt: null,
};
const DEMO_RESEARCH: NonNullable<ServedAdvice["research"]> = {
  used: true,
  findings: 4,
  players: 2,
  newest: "2027-08-20",
  leftOutAsOld: 0,
  leftOutAsMisdated: 0,
  leftOutAsStale: 0,
  leftOutAsDisputed: 0,
  reason: null,
};

/** No two picks in a row here: the chances are about the following pick itself. */
const followedBy = (pick: number | null) => ({ followingPickNo: pick, waitingPickNo: pick });

export function demoAdvice(options: DemoOptions): ServedAdvice {
  const { picksMade, slot } = options;
  const snapshot = demoSnapshot(options);
  const team = snapshot.teams.find((candidate) => candidate.managerId === `m${slot}`);
  const next = nextPickOf(slot, picksMade);
  const following = nextPickOf(slot, picksMade, 1);
  const onTheClock = next === picksMade + 1;
  const open = team?.openSlots ?? {};
  const scored = DEMO_PLAYERS.slice(picksMade).map((player) => {
    const starts =
      (open[player.position] ?? 0) > 0 || (player.position !== "QB" && (open.FLEX ?? 0) > 0);
    const over = player.points - (REPLACEMENT[player.position] ?? 170);
    const teamValue = Math.max(1, Math.round((starts ? over : over * 0.45) * 10) / 10);
    const pHere = onTheClock ? 1 : chanceThere(player.adp, next);
    const stays =
      following === null
        ? null
        : Math.min(1, chanceThere(player.adp, following) / Math.max(pHere, 0.001));
    // Waiting costs little for a player who will still be there.
    const score = Math.round(teamValue * (1 + 0.35 * (1 - (stays ?? 0))) * 10) / 10;
    return { player, starts, teamValue, pHere, stays, score };
  });
  scored.sort((a, b) => b.score - a.score);
  const top = scored[0]?.score ?? 0;
  const options_: Option[] = scored.slice(0, 30).map((entry, index) => ({
    playerId: entry.player.id,
    name: entry.player.name,
    position: entry.player.position,
    nflTeam: entry.player.team,
    points: entry.player.points,
    value: entry.teamValue,
    teamValue: entry.teamValue,
    role: entry.starts ? "starter" : "bench",
    slot: entry.starts
      ? (open[entry.player.position] ?? 0) > 0
        ? entry.player.position
        : "FLEX"
      : null,
    depth: entry.starts ? null : 1,
    replaces: null,
    pHere: entry.pHere,
    stays: entry.stays,
    nextBest: Math.round((top - entry.teamValue * 0.6) * 10) / 10,
    score: entry.score,
    behindBest: Math.round((top - entry.score) * 10) / 10,
    pTop: onTheClock ? null : Math.round(entry.pHere * 0.4 * 100) / 100,
    findings: index < 2 ? DEMO_FINDINGS : [],
  }));
  return {
    injuries: {},
    advice: {
      draftId: DEMO_DRAFT_ID,
      engineVersion: options.version ?? picksMade,
      managerId: `m${slot}`,
      onTheClock,
      pickNo: next,
      ...followedBy(following),
      oddsEngineVersion: options.version ?? picksMade,
      replacement: REPLACEMENT,
      waiver: REPLACEMENT,
      rosterWithoutProjection: [],
      findingsWithoutAPlayer: 0,
      auction: null,
      advice: {
        options: options_,
        lookedAhead: following !== null,
        orderedBy: "advice",
        whyNotAhead: null,
        ruledOut: {},
        openSlots: Object.keys(open).filter((key) => key !== "BN") as RosterSlot[],
        unfilledSlots: [],
        candidates: scored.length,
      },
    },
    projections: { ...DEMO_PROJECTIONS, players: DEMO_PLAYERS.length },
    noOddsBecause: null,
    planPending: false,
    research: { ...DEMO_RESEARCH },
    dynasty: null,
  };
}

/** The demo players' ages on September 1, 2027, from Sleeper's player list (read
 * 2026-12-14). */
const DEMO_AGES: Readonly<Record<string, number>> = {
  "Ja'Marr Chase": 27.5,
  "Bijan Robinson": 25.6,
  "Justin Jefferson": 28.2,
  "Jahmyr Gibbs": 25.5,
  "CeeDee Lamb": 28.4,
  "Saquon Barkley": 30.6,
  "Puka Nacua": 26.3,
  "Amon-Ra St. Brown": 27.9,
  "Christian McCaffrey": 31.2,
  "Malik Nabers": 24.1,
  "De'Von Achane": 25.9,
  "Nico Collins": 28.5,
  "Ashton Jeanty": 23.7,
  "Brian Thomas Jr.": 24.9,
  "Derrick Henry": 33.7,
  "Drake London": 26.1,
  "Jonathan Taylor": 28.6,
  "A.J. Brown": 30.2,
  "Josh Jacobs": 29.6,
  "Brock Bowers": 24.7,
  "Josh Allen": 31.3,
  "Ladd McConkey": 25.8,
  "Bucky Irving": 25.0,
  "Lamar Jackson": 30.6,
  "Tyreek Hill": 33.5,
  "Chase Brown": 27.4,
  "Garrett Wilson": 27.1,
  "Jaxon Smith-Njigba": 25.5,
  "Kenneth Walker III": 26.9,
  "Jalen Hurts": 29.1,
  "Trey McBride": 27.8,
  "Kyren Williams": 27.0,
  "Breece Hall": 26.3,
  "Tee Higgins": 28.6,
  "James Cook": 27.9,
  "Jayden Daniels": 26.7,
  "DJ Moore": 30.4,
  "Mike Evans": 34.0,
  "Alvin Kamara": 32.1,
  "George Kittle": 33.9,
  "Sam LaPorta": 26.6,
  "Joe Burrow": 30.7,
  "Jaylen Waddle": 28.8,
  "Davante Adams": 34.7,
  "Omarion Hampton": 24.5,
  "DK Metcalf": 29.7,
  "Courtland Sutton": 31.9,
  "James Conner": 32.3,
  "Patrick Mahomes": 32.0,
  "Zay Flowers": 27.0,
  "TreVeyon Henderson": 24.9,
  "Terry McLaurin": 32.0,
  "T.J. Hockenson": 30.2,
  "David Montgomery": 30.2,
  "DeVonta Smith": 28.8,
  "Baker Mayfield": 32.4,
  "Xavier Worthy": 24.3,
  "D'Andre Swift": 28.6,
  "Mark Andrews": 32.0,
  "Aaron Jones": 32.7,
};

/** The same advice as a dynasty draft's: each option's age and points over the next
 * three seasons (the calibrated horizon), falling faster the older he is (a rough stand-in for the server's age
 * curves). A rookie draft reuses the demo's veterans, so it shows no ages. */
export function demoDynasty(advice: AdviceMessage, kind: "startup" | "rookie"): AdviceMessage {
  const players = advice.advice.advice.options.map((option) => {
    const age = kind === "rookie" ? null : (DEMO_AGES[option.name] ?? null);
    const keep = Math.max(0.6, Math.min(0.98, 1.05 - ((age ?? 22) - 21) * 0.035));
    const seasons = [0, 1, 2].map((year) => Math.round(option.points * keep ** year * 10) / 10);
    return { playerId: option.playerId, age, seasons };
  });
  return {
    ...advice,
    noOddsBecause: "dynasty drafts are not predicted",
    dynasty: {
      kind,
      pool: kind === "rookie" ? "rookies" : "all",
      calibrated: false,
      horizon: 3,
      firstSeason: 2027,
      players,
    },
  };
}

/** The three messages a client is sent for one state of the demo draft. */
export function demoMessages(
  options: DemoOptions,
): [LiveMessage, AvailabilityMessage, AdviceMessage] {
  return [
    {
      type: "live",
      feed: "following",
      feedError: null,
      takesHints: true,
      beatSeconds: 5,
      pauseStartMinute: null,
      pauseEndMinute: null,
      snapshot: demoSnapshot(options),
    },
    { type: "availability", report: demoReport(options) },
    { type: "advice", ...demoAdvice(options) },
  ];
}

export type { ChannelMessage };

/** Made-up news from live checks between picks on the advice's first and third
 * options, for the demo page's `?state=news` and the tests. Nothing here is real. */
export function demoNews(advice: AdviceMessage): NewsMessage {
  const options = advice.advice.advice.options;
  const checkedAt = "2027-08-28T17:58:10Z";
  const flags: NewsFlag[] = [];
  const first = options[0];
  if (first !== undefined) {
    flags.push({
      playerId: first.playerId,
      kind: "injury",
      severity: "minor",
      summary: "Made-up demo news: limited at practice with a sore ankle, called precautionary.",
      links: ["https://example.com/news/practice-report"],
      checkedAt,
    });
  }
  const third = options[2];
  if (third !== undefined) {
    flags.push({
      playerId: third.playerId,
      kind: "depth_chart",
      severity: "major",
      summary: "Made-up demo news: moved to the second team behind a newly signed starter.",
      links: ["https://example.com/news/depth-chart", "https://example.org/beat-writer"],
      checkedAt,
    });
  }
  return { type: "news", flags };
}

/** The demo draft as a $200 auction after `picksMade` sales, for the demo page's
 * `?state=auction`: the board, and the value sheet for the person's team. Prices
 * and worth are invented from the list order and the made-up points. */
/** `late`: the rivals are short of money, so nothing drains them and the panel
 * suggests players to put up and buy instead (`?state=auctionbuy`). */
export function demoAuctionMessages(
  options: DemoOptions,
  late = false,
): [LiveMessage, AdviceMessage] {
  const [live, , advice] = demoMessages(options);
  const prices = [52, 47, 44, 40, 37, 33, 30, 28, 26, 24];
  const snapshot = structuredClone(live.snapshot) as {
    -readonly [K in keyof DraftSnapshot]: DraftSnapshot[K];
  };
  snapshot.context = {
    ...snapshot.context,
    settings: { ...snapshot.context.settings, draftType: "auction", auctionBudget: 200 },
  };
  snapshot.onTheClock = null;
  snapshot.turns = snapshot.turns.map((turn) => ({ ...turn, nextPickNo: null, picksBefore: null }));
  snapshot.picks = snapshot.picks.map((pick, i) => ({
    ...pick,
    auctionAmount: prices[i % 10] ?? 1,
  }));
  snapshot.teams = snapshot.teams.map((team) => {
    const spent = snapshot.picks
      .filter((pick) => pick.manager.platformId === team.managerId)
      .reduce((sum, pick) => sum + (pick.auctionAmount ?? 0), 0);
    const left = 200 - spent;
    return {
      ...team,
      budgetSpent: spent,
      budgetLeft: left,
      maxBid: left - (team.rosterSpotsLeft - 1),
    };
  });
  const me = snapshot.teams.find((team) => team.managerId === `m${options.slot}`);
  const left = DEMO_PLAYERS.slice(options.picksMade);
  const sheet = left.slice(0, 30).map((player, i) => {
    const price = Math.max(1, Math.round(46 - i * 1.6));
    const worth = Math.max(1, Math.round(price + ((i * 7) % 11) - 5));
    return {
      playerId: player.id,
      name: player.name,
      position: player.position,
      nflTeam: player.team,
      points: player.points,
      gain: worth,
      worth,
      price,
      bidUpTo: Math.min(worth, me?.maxBid ?? worth),
      priceLow: price >= 3 ? Math.max(1, Math.round(price * 0.6)) : null,
      priceHigh: price >= 3 ? Math.round(price * 1.6) : null,
    };
  });
  const served = advice.advice;
  return [
    { ...live, snapshot },
    {
      ...advice,
      noOddsBecause: "an auction has no pick order to predict",
      advice: {
        ...served,
        onTheClock: false,
        pickNo: null,
        ...followedBy(null),
        oddsEngineVersion: null,
        advice: { ...served.advice, options: [] },
        auction: {
          budgetLeft: me?.budgetLeft ?? 200,
          spotsLeft: me?.rosterSpotsLeft ?? ROUNDS,
          maxBid: me?.maxBid ?? 186,
          othersMaxBid: Math.max(...snapshot.teams.map((team) => team.maxBid ?? 0)),
          roomMoney: snapshot.teams.reduce((sum, team) => sum + (team.budgetLeft ?? 0), 0),
          dollarsPerPoint: 0.4,
          myDollarsPerPoint: 0.38,
          roomHeat: 1.2,
          ...{ pricesMissing: 0, onBlock: null },
          options: [...sheet].sort((a, b) => b.worth - a.worth).slice(0, 25),
          nominate: late ? [] : sheet.filter((row) => row.price > row.worth).slice(0, 3),
        },
      },
    },
  ];
}

/** The demo auction's player on the block: the sheet's most valuable player, put up
 * by team 3, who holds the bid at about half his likely price, with 42 seconds to go
 * at `nowMs`. As the Sleeper page tap tells it. */
export function demoAuctionBlock(advice: AdviceMessage, nowMs: number): BlockNews {
  const top = advice.advice.auction?.options[0];
  if (top === undefined) return { block: null, at: nowMs };
  const block = {
    playerId: top.playerId.replace("sleeper:", ""),
    bid: Math.max(1, Math.round(top.price / 2)),
    bidderSlot: 3,
    nominatorSlot: 3,
    endsAt: nowMs + 42_000,
  };
  return { block, at: nowMs };
}

const DEMO_GRADES = ["A", "A-", "B+", "B+", "B", "B", "B-", "C+", "C+", "C", "C-", "D"];
const DEMO_LINEUP: readonly (readonly [RosterSlot, string])[] = [
  ["QB", "QB"],
  ["RB", "RB1"],
  ["RB", "RB2"],
  ["WR", "WR1"],
  ["WR", "WR2"],
  ["TE", "TE"],
  ["FLEX", "FLEX"],
  ["K", "K"],
  ["DEF", "DEF"],
  ["BN", "BENCH"],
];

const DEMO_KICKERS = [
  "Brandon Aubrey",
  "Jake Bates",
  "Cameron Dicker",
  "Chase McLaughlin",
  "Ka'imi Fairbairn",
  "Tyler Bass",
];
const DEMO_DEFENCES = [
  "Broncos",
  "Ravens",
  "Steelers",
  "Eagles",
  "Texans",
  "Vikings",
  "Bills",
  "Lions",
];

/** A demo player of the slot's position, different for each team, so the
 * demo lineup reads true (a QB in the QB slot). */
function demoPlayerFor(kind: RosterSlot, label: string, slot: number): string | null {
  if (kind === "BN") return null;
  if (kind === "K") return DEMO_KICKERS[(slot - 1) % DEMO_KICKERS.length] ?? null;
  if (kind === "DEF") return `${DEMO_DEFENCES[(slot - 1) % DEMO_DEFENCES.length] ?? "Bills"} D/ST`;
  const fits = (position: string): boolean =>
    kind === "FLEX"
      ? position === "RB" || position === "WR" || position === "TE"
      : position === kind;
  const pool = DEMO_PLAYERS.filter((one) => fits(one.position));
  const depth = label.endsWith("2") ? 1 : kind === "FLEX" ? 2 : 0;
  return pool.length === 0 ? null : (pool[((slot - 1) * 2 + depth) % pool.length]?.name ?? null);
}

function demoTeamReport(rank: number, slot: number): TeamReport {
  const win = 0.585 - rank * 0.014;
  const points = 1690 + (6.5 - rank) * 22;
  const lineup: SlotStrength[] = DEMO_LINEUP.map(([kind, label], i) => ({
    slot: kind,
    label,
    playerName: demoPlayerFor(kind, label, slot),
    points: kind === "BN" ? 40 - rank : 18 - i * 1.2 - rank * 0.15,
    leagueRank: ((rank + i * 5) % DEMO_TEAMS) + 1,
  }));
  return {
    managerId: `m${slot}`,
    slot,
    name: TEAM_NAMES[slot - 1] ?? `Team ${slot}`,
    powerRank: rank,
    grade: DEMO_GRADES[rank - 1] ?? "C",
    points,
    pointsLow: points - 140,
    pointsHigh: points + 150,
    winRate: win,
    playoffs: Math.max(0.05, 0.86 - rank * 0.065),
    title: Math.max(0.01, 0.2 - rank * 0.016),
    finishBest: Math.max(1, rank - 4),
    finishWorst: Math.min(DEMO_TEAMS, rank + 5),
    lineup,
    strengths: lineup.filter((one) => one.leagueRank <= 3).map((one) => one.label),
    weakSpots: lineup.filter((one) => one.leagueRank >= 10).map((one) => one.label),
    market: {
      unit: "picks",
      gain: 14 - rank * 2,
      leagueRank: rank,
      bestValue: {
        playerName: DEMO_PLAYERS[slot + 40]?.name ?? "A player",
        position: DEMO_PLAYERS[slot + 40]?.position ?? null,
        pickNo: 70 + slot,
        adp: 52 + slot,
        paid: null,
        expectedPrice: null,
        gain: 18,
      },
      biggestReach:
        rank > 6
          ? {
              playerName: DEMO_PLAYERS[slot + 60]?.name ?? "A player",
              position: DEMO_PLAYERS[slot + 60]?.position ?? null,
              pickNo: 30 + slot,
              adp: 49 + slot,
              paid: null,
              expectedPrice: null,
              gain: -19,
            }
          : null,
    },
    withoutProjection: [],
  };
}

/** The finished demo draft's report, for the demo page's `?state=report`. The
 * numbers are invented; only their shape is the server's. */
export function demoDraftReport(): ReportMessage {
  const order = [7, 3, 11, 1, 9, 5, 12, 2, 8, 4, 10, 6];
  return {
    type: "report",
    report: {
      draftId: DEMO_DRAFT_ID,
      engineVersion: 180,
      draftType: "snake",
      seasons: 2000,
      regularWeeks: 14,
      playoffTeams: 6,
      leagueSettings: true,
      roundWeeks: [],
      reseed: false,
      medianGame: false,
      guillotine: false,
      divisions: 0,
      teams: order.map((slot, i) => demoTeamReport(i + 1, slot)),
    },
    projections: DEMO_PROJECTIONS,
    research: null,
  };
}

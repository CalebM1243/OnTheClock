// The made-up league in the user guide's pictures: one week that adds up, with invented
// players (no real names, faces or leagues). Shapes: src/core/api.gen.ts.

/** The Tuesday the pictures are taken, before the week's games. */
export const GUIDE_NOW = "2026-12-15T17:00:00Z";
const WEEK = 15;
const SUNDAY = "2026-12-20T18:00:00Z";
const READ_AT = "2026-12-15T16:30:00Z";
const CLAIMS_RUN = "2026-12-16T08:00:00Z";

/** Everyone in the league's pictures: position, club, opponent, points this week. */
const PEOPLE = {
    "Aiden Cross": ["QB", "BUF", "vs MIA", 20.4],
    "Rivera Stone": ["RB", "ATL", "@ CAR", 16.2],
    "Devon Pryce": ["RB", "DET", "@ GB", 0],
    "Jamal Frost": ["RB", "KC", "vs LV", 9.8],
    "Marcus Dell": ["WR", "CIN", "vs CLE", 17.1],
    "Colt Reyes": ["WR", "DAL", "vs NYG", 13.1],
    "Eli Marsh": ["WR", "LAR", "@ SEA", 9.1],
    "Quincy Adeyemi": ["TE", "ARI", "vs SF", 10.6],
    "Tyrell Hobbs": ["WR", "MIN", "@ CHI", 11.4],
    "Jo Lindqvist": ["K", "PHI", "vs WAS", 8.4],
    "Denver Broncos": ["DEF", "DEN", "vs TEN", 7.9],
    "Nate Okafor": ["RB", "PHI", "vs WAS", 11.2],
    "Silas Boone": ["WR", "BAL", "@ PIT", 9.9],
    "Reid Calloway": ["RB", "HOU", "@ IND", 4.6],
    "Hollis Grant": ["WR", "NE", "@ NYJ", 5.8],
};

function lineupPlayer(name, extra = {}) {
    const [position, team, opponent, projected] = PEOPLE[name];
    return {
        playerId: name,
        name,
        position,
        team,
        opponent,
        kickoff: SUNDAY,
        injury: null,
        projected,
        low: Math.round(projected * 0.4),
        high: Math.round(projected * 1.7),
        counted: null,
        ...extra,
    };
}

function waiverPlayer(name) {
    const [position, team, , projected] = PEOPLE[name];
    return {
        playerId: name,
        name,
        position,
        team,
        injury: null,
        updatedAt: null,
        perGame: projected,
        projected,
    };
}

const BEST = [
    ["QB", "Aiden Cross"],
    ["RB", "Rivera Stone"],
    ["RB", "Jamal Frost"],
    ["WR", "Marcus Dell"],
    ["WR", "Colt Reyes"],
    ["TE", "Quincy Adeyemi"],
    ["FLEX", "Tyrell Hobbs"],
    ["K", "Jo Lindqvist"],
    ["DEF", "Denver Broncos"],
];

const total = BEST.reduce((sum, [, name]) => sum + PEOPLE[name][3], 0);
/** What the two changes below add together. */
const CHANGES = 13.8;

export function guideLineup() {
    return {
        week: WEEK,
        team: "Your team",
        opponent: "Gridiron Gurus",
        teamId: "1",
        opponentId: "2",
        noOdds: null,
        notes: [],
        startersKnown: true,
        fine: false,
        oddsSet: 0.41,
        oddsBest: 0.58,
        oddsIfTheyFix: null,
        pointsSet: Math.round((total - CHANGES) * 10) / 10,
        pointsBest: Math.round(total * 10) / 10,
        opponentPoints: 108.4,
        holes: [
            {
                slot: "RB",
                player: lineupPlayer("Devon Pryce", { injury: "Out" }),
                reason: "Out",
                fix: {
                    start: lineupPlayer("Jamal Frost"),
                    sit: null,
                    pointsChange: 9.8,
                    oddsChange: 0.12,
                    moves: [],
                },
            },
        ],
        changes: [
            {
                start: lineupPlayer("Colt Reyes"),
                sit: lineupPlayer("Eli Marsh"),
                pointsChange: 4,
                oddsChange: 0.05,
                moves: [],
            },
        ],
        upside: null,
        closeCalls: [],
        best: BEST.map(([slot, name]) => ({ slot, player: lineupPlayer(name) })),
        projectionsAt: READ_AT,
        autoSubs: [],
    };
}

function claim(add, drop, bid, gain) {
    return {
        add: waiverPlayer(add),
        drop: waiverPlayer(drop),
        bid,
        gain,
        overLimit: null,
        toIr: null,
        fromNextWeek: false,
        weeksLeft: null,
        addable: "claim",
        claimRuns: CLAIMS_RUN,
    };
}

export function guideWaivers() {
    return {
        week: WEEK,
        budgetLeft: 41,
        newsWindow: null,
        refreshSeconds: null,
        projectionsAt: READ_AT,
        starters: BEST.map(([, name]) => name),
        roster: BEST.map(([, name]) => waiverPlayer(name)),
        moves: [
            claim("Nate Okafor", "Reid Calloway", 7, 6.2),
            claim("Silas Boone", "Hollis Grant", 2, 2.8),
        ],
        irReturns: [],
        trendingAt: null,
        trending: [],
    };
}

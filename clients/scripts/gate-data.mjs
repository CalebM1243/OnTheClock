// Made-up answers for the sign-in pictures (scripts/gate-images.mjs): invented players
// with a real club's letters, no photos. Nothing here is anyone's league.

export const NAMES = [
    "Jordan Reyes",
    "Marcus Tolliver",
    "Devon Calloway",
    "Eli Branson",
    "Tyree Haskins",
    "Cole Whitaker",
    "Amari Boyd",
    "Nate Kessler",
    "Jamal Frost",
    "Aiden Cross",
    "Rafael Okonkwo",
    "Quincy Adeyemi",
    "Devon Pryce",
    "Miles Donnelly",
    "Theo Marchetti",
    "Isaiah Lockett",
    "Corey Vantreese",
    "Dante Merriweather",
    "Grant Ashby",
    "Luis Ferreira",
];
const CLUBS = ["BUF", "SF", "DAL", "MIN", "CIN", "KC", "MIA", "BAL", "DET", "PHI"];
const who = (i) => NAMES[i % NAMES.length];
const club = (i) => CLUBS[i % CLUBS.length];
const some = (count, make) => Array.from({ length: count }, (_, i) => make(i));

/** The test answers call their players "Player 1": every answer gets invented names. */
export const invented = (body) =>
    body
        .replace(/Alexandrina Featherstonehaugh-Montgomery/g, who(0))
        .replace(/The Extraordinarily Long Team Name/g, "Night Owls")
        .replace(/\bBo Back\b/g, who(1))
        .replace(/(?:\b(?:QB|RB|WR|TE|K) )?\bPlayer(?: Number)? (\d+)\b/g, (_, n) =>
            who(Number(n)),
        );

const starter = (i, projected, more) => ({
    playerId: `s${i}`,
    name: who(i),
    position: "WR",
    team: club(i),
    opponent: club(i + 3),
    home: i === 0,
    kickoff: "2027-11-07T18:00:00Z",
    injury: null,
    projected,
    counted: null,
    rain: null,
    why: null,
    ...more,
});

const luck = (i, touchdowns, expected) => ({
    playerId: `t${i}`,
    name: who(i),
    position: ["RB", "WR", "TE"][i % 3],
    team: club(i),
    games: 11,
    touchdowns,
    expected,
    difference: touchdowns - expected,
    points: 182.4,
    expectedPoints: 164.1,
});

/** A made-up man who moved on his club's depth chart. */
const rose = (i, club, before, after) => {
    const { playerId, name, position } = moved(i, club, club);
    return { playerId, name, position, club, wasClub: null, before, after, day: "2027-08-14" };
};

const moved = (i, before, after) => ({
    playerId: `m${i}`,
    name: who(i),
    position: ["WR", "RB", "TE", "QB"][i % 4],
    before,
    after,
    day: "2027-03-14",
    points: 212.4 - i * 21,
    place: 12 + i * 5,
    targetShare: 0.24 - i * 0.03,
    carryShare: 0,
});

const playing = (i, way, snapsBefore, snapsNow) => ({
    playerId: `p${i}`,
    espnId: null,
    name: who(i),
    position: ["WR", "RB", "TE"][i % 3],
    team: club(i),
    way,
    weeks: [11, 12],
    snapsBefore,
    snapsNow,
    targetsBefore: 3,
    targetsNow: 8.5,
    carriesBefore: 1,
    carriesNow: 2.5,
    leftEarly: [],
});

const ranked = (i) => ({
    rank: i + 1,
    playerId: `k${i}`,
    name: who(i),
    position: ["RB", "WR", "TE"][i % 3],
    team: club(i),
    injury: i === 2 ? "Questionable" : null,
    opponent: club(i + 4),
    home: i % 2 === 0,
    kickoff: "2027-10-03T17:00:00Z",
    state: "upcoming",
    points: 24.6 - i * 1.3,
    scored: null,
    move: i % 4 === 0 ? 2 : i % 4 === 1 ? -3 : null,
});

const rookie = (i) => ({
    playerId: `r${i}`,
    name: who(i + 5),
    position: ["RB", "WR", "WR", "TE", "QB"][i % 5],
    team: club(i),
    draftRound: 1,
    draftPick: 4 + i * 5,
    undrafted: false,
    depth: 1 + (i % 2),
    injury: null,
    adp: 18 + i * 11,
    adpChange: i % 3 === 0 ? 4 : null,
    points: 214 - i * 14,
    valueRank: 14 + i * 9,
});

const game = (away, home, hours, more) => ({
    away,
    home,
    kickoff: new Date(Date.UTC(2027, 9, 3, 17 + hours)).toISOString(),
    stadium: null,
    city: null,
    roof: "outdoors",
    sky: "ready",
    forecastFrom: null,
    rainMm: 0,
    tempF: 61,
    rain: false,
    counted: false,
    awayPoints: 20.5,
    homePoints: 23.5,
    ...more,
});

const totals = (lineups, gain) => ({
    lineups,
    realPoints: 1500,
    advisedPoints: 1500 + gain,
    gain,
    gainPerWeek: gain / 17,
    realPlace: 6,
    advisedPlace: 3,
    realWinRate: 0.48,
    advisedWinRate: 0.55,
    realPlayoffs: 0.4,
    advisedPlayoffs: 0.61,
    realTitle: 0.06,
    advisedTitle: 0.12,
});

const drafted = (i, points) => ({
    playerId: `d${i}`,
    name: who(i),
    position: ["RB", "WR", "QB", "TE"][i % 4],
    nflTeam: club(i),
    seasonPoints: points,
    adviceValue: 100,
});

const REWIND = {
    season: "2026",
    week: "2026-W35",
    teams: 12,
    rounds: 15,
    seat: 4,
    strategy: "advice",
    oddsNote: null,
    scoring: "weekly",
    substitutions: 0,
    gone: 0,
    fellBack: 0,
    totals: { wire: totals("wire", 151), best: totals("best", 118) },
    picks: some(15, (r) => {
        const agreed = r % 3 !== 1;
        const real = drafted(r, 260 - r * 14);
        return {
            pickNo: r * 12 + 4,
            round: r + 1,
            real,
            advised: agreed ? real : drafted(r + 7, 300 - r * 12),
            agreed,
            valueGap: agreed ? 0 : 8 + r,
        };
    }),
};

export const DRAFTS = [
    {
        draftId: "1250000000000000001",
        season: "2026",
        name: "Sunday Night League",
        startedAt: 1787788800000,
        week: "2026-W35",
        draftType: "snake",
        mock: false,
        teams: 12,
        rounds: 15,
        problem: null,
    },
];

const corrected = (i, before, after, stat) => ({
    playerId: `c${i}`,
    name: who(i),
    position: ["QB", "RB", "WR"][i % 3],
    team: club(i),
    before,
    after,
    stats: [],
    ...stat,
});

const season = (year, wins, losses) => ({ season: year, wins, losses, ties: 0 });

const career = (i, name, place, wins, title) => ({
    kind: "counted",
    leagueId: `9000000000000000${i}`,
    name,
    season: String(2026 - i),
    place,
    teams: 12,
    wins,
    losses: 14 - wins,
    ties: 0,
    points: 1712.4 - i * 41,
    pointsPlace: place + 1,
    playoffs: place <= 6,
    title,
});

const trend = (i) => ({
    playerId: String(100 + i),
    name: who(i + 3),
    position: ["RB", "WR", "TE"][i % 3],
    team: club(i),
    injury: i === 2 ? "Questionable" : null,
    count: 120000 - i * 14000,
    opponent: `@ ${club(i + 2)}`,
    fact: null,
});

/** Made-up chances near the goal line. */
const zone = (carries, targets, share) => ({
    carries,
    targets,
    catches: Math.round(targets * 0.6),
    touchdowns: Math.round((carries + targets) / 4),
    club: Math.round((carries + targets) / share),
});
const nearGoal = (i) => ({
    playerId: `n${i}`,
    espnId: null,
    name: who(i),
    position: ["RB", "RB", "WR", "TE"][i % 4],
    team: club(i),
    inside20: zone(34 - i * 3, 8 + (i % 3) * 3, 0.62 - i * 0.04),
    inside10: zone(19 - i * 2, 4 + (i % 2) * 2, 0.64 - i * 0.04),
    inside5: zone(11 - i, 2, 0.66 - i * 0.04),
});

/** A made-up first round of the NFL playoffs. */
const star = (i, team, points) => ({
    playerId: `s${i}`,
    name: who(i),
    position: ["QB", "RB", "WR"][i % 3],
    team,
    points,
});
const playoffGame = (away, home, awayScore, homeScore, more) => ({
    away,
    home,
    conference: "AFC",
    kickoff: "2028-01-15T18:00:00Z",
    state: "over",
    channel: "CBS",
    awayScore,
    homeScore,
    time: null,
    winner: homeScore > awayScore ? home : away,
    players: [star(0, home, 21.4), star(1, away, 17.8), star(2, home, 14.2)],
    ...more,
});
const toCome = { state: "before", winner: null, players: [] };
const nfc = { conference: "NFC" };
const PLAYOFFS = {
    season: 2027,
    status: "open",
    champion: null,
    current: 0,
    weekOff: ["KC", "DET"],
    rounds: [
        {
            name: "Wild card",
            toBeDecided: 0,
            games: [
                playoffGame("MIA", "BUF", 17, 27),
                playoffGame("CIN", "BAL", 24, 20),
                playoffGame("DEN", "HOU", null, null, toCome),
                playoffGame("DAL", "PHI", 20, 23, nfc),
                playoffGame("MIN", "SF", null, null, { ...toCome, ...nfc }),
                playoffGame("TB", "GB", null, null, { ...toCome, ...nfc }),
            ],
        },
        { name: "Divisional", toBeDecided: 4, games: [] },
        { name: "Conference championships", toBeDecided: 2, games: [] },
        { name: "Super Bowl", toBeDecided: 1, games: [] },
    ],
};

/** A made-up playoff pool before the first game. */
const poolClub = (team, seed, champion) => ({
    team,
    conference: "AFC",
    seed,
    out: false,
    gamesLeft: 3,
    divisional: Math.min(0.95, champion * 4),
    conferenceFinal: champion * 2.6,
    superBowl: champion * 1.7,
    champion,
});
const poolPlayer = (i) => ({
    playerId: `q${i}`,
    name: who(i),
    position: ["QB", "RB", "WR", "TE"][i % 4],
    team: ["KC", "BUF", "DET", "PHI"][i % 4],
    injury: i === 2 ? "Questionable" : null,
    out: false,
    games: 17,
    gamesLeft: 3,
    perGame: 22.4 - i * 1.6,
    expected: 49.8 - i * 3.7,
    final: 0,
});
const POOL = {
    season: 2027,
    status: "open",
    champion: null,
    clubs: [
        poolClub("KC", 1, 0.21),
        poolClub("DET", 1, 0.18),
        poolClub("BUF", 2, 0.14),
        poolClub("PHI", 2, 0.12),
    ],
    players: some(8, poolPlayer),
};

/** Address pattern and answer, on top of the League pages' own. */
/** Made-up offenses for the How offenses play picture. */
const offense = (team, points, passShare, pace) => {
    const season = {
        games: 9,
        plays: 62.4,
        pace,
        passShare,
        overExpected: (passShare - 0.57) * 100,
        points,
        sacks: 2.1,
        wrShare: 0.6,
        teShare: 0.2,
        rbShare: 0.2,
        firstBackShare: 0.64,
    };
    return { team, season, recent: season, lastSeason: season, sentence: null };
};

// Round and position: how many of 50 finished among the best 12, 24 and 36.
const SHARES = {
    QB: [0, 40, 41, 42, 30, 32, 20, 31, 28],
    RB: [38, 36, 32, 22, 20, 14, 18, 12, 10],
    WR: [40, 30, 33, 24, 18, 14, 11, 9, 8],
    TE: [45, 44, 42, 41, 22, 30, 21, 16, 26],
};
const picked = (i) => ({
    playerId: null,
    name: NAMES[i],
    team: "KC",
    year: 2019 + i,
    place: i + 1,
});
const DRAFT_ROUNDS = {
    teams: 12,
    years: [2015, 2025],
    rounds: SHARES.RB.map((_, r) => ({
        round: r + 1,
        cells: Object.entries(SHARES).map(([position, made]) => ({
            position,
            drafted: made[r] === 0 ? 0 : 50,
            top12: Math.round(made[r] / 2),
            top24: made[r],
            top36: made[r],
            best: [picked(0), picked(1), picked(2)],
            worst: [picked(3), picked(4), picked(5)],
        })),
    })),
};

const OLD = [1, 2, 6, 12, 22, 33, 41, 38, 35, 30, 24, 17, 10, 6, 3];
const AGES = {
    season: 2027,
    first: 1999,
    last: 2025,
    withoutBirthDate: 0,
    positions: ["QB", "RB", "WR", "TE"].map((position) => ({
        position,
        bars: OLD.map((n, i) => ({ age: 20 + i, top12: n, top24: n * 2, again: n, of: n * 2 })),
        oldest: [],
        youngest: [],
    })),
};

const side = (games, points, targets) => ({ games, points, targets, carries: 0 });
const splitPlayer = (i) => ({
    playerId: String(i),
    espnId: null,
    name: who(i),
    position: "WR",
    team: club(i),
});
const SPLITS = {
    closed: null,
    rows: some(4, (i) => ({
        player: splitPlayer(i * 2),
        teammate: {
            player: splitPlayer(i * 2 + 1),
            withHim: side(10 - i, 9.4 + i, 5.5),
            withoutHim: side(3, 21.6 - i, 9),
            weeksWith: [1, 2, 3],
            weeksWithout: [4, 5, 6],
        },
    })),
};

export const EXTRA = [
    ["**/api/v1/ages?**", AGES],
    ["**/api/v1/nfl/splits?**", SPLITS],
    ["**/api/v1/near-goal?**", { season: 2027, through: 11, rows: some(8, nearGoal) }],
    ["**/api/v1/nfl/playoffs", PLAYOFFS],
    ["**/api/v1/nfl/playoffs/mine**", { failed: false, players: [] }],
    ["**/api/v1/playoff-pool?**", POOL],
    [
        "**/api/v1/offenses",
        {
            season: 2026,
            through: 9,
            lastSeason: 2025,
            teams: [
                offense("BUF", 29, 0.55, 26.1),
                offense("KC", 26, 0.63, 28.4),
                offense("DET", 28, 0.51, 25.3),
                offense("SF", 24, 0.48, 30.6),
                offense("CIN", 23, 0.66, 27.2),
                offense("NYJ", 17, 0.58, 29.5),
            ],
        },
    ],
    [
        "**/api/v1/injuries",
        {
            season: 2027,
            week: 5,
            published: "2027-10-02T07:01:00Z",
            games: [
                {
                    away: "DEN",
                    home: "KC",
                    kickoff: "2027-10-03T20:25:00Z",
                    days: ["2027-09-29", "2027-09-30", "2027-10-01"],
                    players: [
                        {
                            playerId: "made-up-1",
                            name: "Sam Example",
                            team: "KC",
                            position: "RB",
                            injury: "Hamstring",
                            practice: ["none", "limited", "full"],
                            status: "Questionable",
                            tag: null,
                            tagAt: null,
                        },
                        {
                            playerId: "made-up-2",
                            name: "Al Sample",
                            team: "DEN",
                            position: "WR",
                            injury: "Ankle",
                            practice: ["none", "none", "none"],
                            status: "Out",
                            tag: null,
                            tagAt: null,
                        },
                    ],
                },
            ],
        },
    ],
    [
        "**/api/v1/start?**",
        {
            week: 9,
            message: null,
            asOf: null,
            rainPending: false,
            players: [starter(0, 16.8), starter(1, 12.4), starter(3, 9.1)],
        },
    ],
    [
        "**/api/v1/today?**",
        {
            today: "2027-08-14",
            days: 7,
            missing: [],
            rows: [0, 1, 2, 3].map((i) => ({
                playerId: `m${i}`,
                espnId: null,
                name: who(i),
                position: "WR",
                team: ["KC", "DAL", "BUF", "DET"][i],
                known: true,
                day: i < 2 ? "2027-08-14" : "2027-08-13",
                facts: [
                    { kind: "injury", before: "Questionable", after: "Out" },
                    { kind: "club", before: "NYJ", after: "DAL" },
                    { kind: "snaps", before: "41", after: "78" },
                    { kind: "adds", before: null, after: "1" },
                ].slice(i, i + 1),
            })),
        },
    ],
    [
        "**/api/v1/depth-changes?**",
        {
            since: "2027-08-01",
            changes: [rose(0, "KC", 3, 1), rose(1, "DAL", 1, 2), rose(2, "BUF", 4, 2)],
        },
    ],
    [
        "**/api/v1/club-changes",
        {
            since: "2027-03-01",
            season: 2026,
            changes: [moved(0, "NYJ", "KC"), moved(1, "SF", "DAL"), moved(2, "MIA", "BUF")],
        },
    ],
    [
        "**/api/v1/touchdown-luck?**",
        {
            season: 2027,
            throughWeek: 11,
            more: [luck(0, 14, 8.3), luck(1, 9, 5.1), luck(3, 8, 5.9)],
            fewer: [luck(2, 2, 6.4), luck(4, 3, 6.1)],
        },
    ],
    [
        "**/api/v1/nfl/roles",
        {
            through: 12,
            enough: true,
            startersRest: false,
            rows: [playing(0, "up", 38, 71), playing(1, "up", 44, 68), playing(2, "down", 74, 41)],
            newTeam: [],
        },
    ],
    [
        "**/api/v1/rankings**",
        { week: 4, weeks: 1, projectionsAt: null, closed: null, players: some(30, ranked) },
    ],
    [
        "**/api/v1/rookies**",
        {
            season: 2027,
            ppr: 0.5,
            teams: 12,
            adpDays: 7,
            depthDate: "2027-08-20",
            lastSeason: false,
            players: some(8, rookie),
            unnumbered: [],
        },
    ],
    [
        "**/api/v1/nfl/outlook",
        {
            season: 2027,
            week: 5,
            linesReadAt: "2027-10-03T12:00:00Z",
            games: [
                game("MIA", "BUF", 0, { rain: true, rainMm: 2.4, counted: true, tempF: 48 }),
                game("DET", "MIN", 0, { roof: "dome", sky: "indoors", homePoints: 25.5 }),
                game("NYJ", "NE", 3, { awayPoints: 17.5 }),
                game("KC", "DEN", 7, { homePoints: 19.5, awayPoints: 26 }),
            ],
        },
    ],
    [
        "**/api/v1/time-out**",
        {
            first: 2013,
            last: 2025,
            parts: [{ part: "hamstring", label: "Hamstring" }],
            part: "hamstring",
            position: "ALL",
            everyone: { cases: 412, back: [0.3, 0.55, 0.7, 0.8, 0.86, 0.9], again: 0.3 },
            offReserve: { cases: 390, back: [0.32, 0.58, 0.73, 0.83, 0.89, 0.92], again: 0.3 },
            onReserve: { cases: 22, back: null, again: null },
            hurt: [
                {
                    playerId: "h1",
                    name: who(1),
                    position: "RB",
                    team: club(1),
                    injury: "Questionable",
                    part: "hamstring",
                },
            ],
        },
    ],
    [
        "**/api/v1/corrections?**",
        {
            comparedAt: "2027-10-07T14:00:00Z",
            copied: true,
            season: 2027,
            week: 5,
            weeks: [4, 5],
            players: [corrected(0, 18.4, 20.4), corrected(1, 12.1, 11.1), corrected(2, 9, 9.6)],
        },
    ],
    [
        "**/api/v1/sleeper/career**",
        {
            name: "someone",
            read: 3,
            total: 3,
            stopped: false,
            leagues: [
                career(0, "Sunday Night League", 1, 11, true),
                career(1, "Office League", 4, 9, false),
                career(2, "Old Friends", 2, 10, false),
            ],
            totals: {
                leagues: 3,
                apart: 0,
                leftOut: 0,
                wins: 30,
                losses: 12,
                ties: 0,
                titles: 1,
                playoffs: 3,
                best: null,
                worst: null,
                seasons: [season("2026", 11, 3), season("2025", 9, 5), season("2024", 10, 4)],
                taken: [],
            },
        },
    ],
    ["**/api/v1/draft-rounds**", DRAFT_ROUNDS],
    [
        "**/api/v1/trending",
        { hours: 24, week: 9, added: some(8, trend), dropped: some(4, (i) => trend(i + 8)) },
    ],
    ["**/api/v1/rewind", ["2026"]],
    ["**/api/v1/rewind/sleeper/drafts**", DRAFTS],
    ["**/api/v1/rewind/sleeper/1250**", REWIND],
];

/** The board twice over, for "Your scoring": a full point a catch lifts the receivers. */
export const scoringBoard = (ppr) => {
    const players = some(16, (i) => {
        const position = ["RB", "WR", "TE", "QB"][i % 4];
        const lift = ppr < 1 ? 0 : { WR: 34, TE: 22, RB: -26, QB: -8 }[position];
        const value = 150 - i * 4 + lift;
        return {
            playerId: `sleeper:${i + 1}`,
            name: who(i),
            position,
            team: club(i),
            points: 300 - i * 4 + lift,
            value,
            overallTier: 1,
            positionTier: 1,
            adp: i + 1,
            adpGap: 0,
            label: null,
            adpChange: null,
            injury: null,
        };
    })
        .sort((a, b) => b.value - a.value)
        .map((player, i) => ({ ...player, valueRank: i + 1 }));
    return {
        season: "2027",
        standsInFor: null,
        unread: false,
        source: "madeup",
        teams: 10,
        ppr,
        passTd: 4,
        superflex: false,
        listField: "adp_ppr",
        researchUsed: false,
        adpDays: 7,
        historyDays: 8,
        replacement: {},
        players,
    };
};

/** A made-up week of swaps for the lineup record's picture. */
export function adviceRecord() {
    const man = (playerId, name) => ({ playerId, name, position: "WR", team: "BUF" });
    const swap = (at, verdict, made, startPoints, sitPoints) => ({
        start: man(`${at}a`, NAMES[at * 2]),
        sit: man(`${at}b`, NAMES[at * 2 + 1]),
        expected: 2.4,
        out: false,
        made,
        startPoints,
        sitPoints,
        difference: startPoints - sitPoints,
        verdict,
    });
    const total = { advised: 3, right: 2, wrong: 1, level: 0, unknown: 0, made: 2, points: 9.3 };
    return {
        season: 2027,
        missing: [],
        total: { ...total, outReplaced: 0, outPoints: 0 },
        weeks: [
            {
                week: 4,
                state: "graded",
                swaps: [
                    swap(0, "right", true, 14.2, 6.1),
                    swap(1, "wrong", false, 4.4, 9.0),
                    swap(2, "right", true, 12.8, 7.0),
                ],
            },
        ],
    };
}

/** A made-up league whose champion is you, for the season cards' picture. */
export function championOdds() {
    return {
        weeks: [],
        teams: [],
        swings: [],
        playoffTeams: 2,
        mine: 1,
        teamNames: {},
        bracket: { teams: [{ team: 1, state: "champion", outRound: null }] },
    };
}

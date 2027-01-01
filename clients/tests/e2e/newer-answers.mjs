/** Made-up answers for the pages beside League that the browser checks once saw only as
 * "couldn't load" (#2273). The names are as long as the real ones get: width is what hides
 * things on a small phone. */
import { readFileSync } from "node:fs";

const CLUBS = (
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE " +
    "NO NYG NYJ PHI PIT SEA SF TB TEN WAS"
).split(" ");
const HOLDERS = ["taken", "yours", "free", "taken", "free"];
const bye = (at, week) => at % 11 === 4 && week === 1;

const STREAMERS = {
    week: 11,
    weeks: [11, 12, 13, 14],
    scoring: "league",
    spots: ["DEF", "K"],
    projectionsRead: true,
    linesAt: null,
    rows: CLUBS.map((team, at) => ({
        team,
        name:
            at % 2 ? "Jacksonville Jaguars" : at % 4 ? "Christopher Vanderlinden" : `${team} D/ST`,
        opponentTotal: 17 + (at % 9),
        started: false,
        holder: HOLDERS[at % HOLDERS.length],
        holderName: at % 3 === 0 ? "The Longest Team Name Anyone Ever Typed" : "Gravy Boat",
        cells: [11, 12, 13, 14].map((week, n) => ({
            week,
            bye: bye(at, n),
            home: (at + n) % 2 === 0,
            opponent: bye(at, n) ? null : CLUBS[(at + n + 1) % CLUBS.length],
            points: bye(at, n) ? null : Math.round((11 - at * 0.25 + (n % 2)) * 10) / 10,
        })),
    })),
};

const game = (away, home, hours, more) => ({
    away,
    home,
    kickoff: new Date(Date.UTC(2027, 9, 3, 17 + hours)).toISOString(),
    stadium: "A Made Up Stadium With A Long Name",
    city: "Buffalo",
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
const OUTLOOK = {
    season: 2027,
    week: 5,
    linesReadAt: "2027-10-03T12:00:00Z",
    games: [
        game("MIA", "BUF", 0, { rain: true, rainMm: 2.4, counted: true }),
        game("DET", "MIN", 0, { roof: "dome", sky: "indoors", stadium: null, city: null }),
        game("NYJ", "NE", 3, { sky: "later", forecastFrom: "2027-10-01T23:00:00Z" }),
        game("KC", "DEN", 7, { sky: "nowhere", awayPoints: null, homePoints: null }),
    ],
};

const role = (at, name, way) => ({
    playerId: `role${at}`,
    espnId: null,
    name,
    position: ["RB", "WR", "TE"][at % 3],
    team: CLUBS[at],
    way,
    weeks: [9, 10],
    leftEarly: at % 2 ? [10] : [],
    snapsBefore: 0.31,
    snapsNow: way === "up" ? 0.78 : 0.12,
    carriesBefore: 0.22,
    carriesNow: way === "up" ? 0.61 : 0.08,
    targetsBefore: 0.11,
    targetsNow: way === "up" ? 0.27 : 0.04,
});
const ROLES = {
    enough: true,
    through: 10,
    startersRest: true,
    rows: [
        role(0, "Christopher Longlastname-Hyphenated", "up"),
        role(1, "Sam Sample", "up"),
        role(2, "Marquez Valdes-Scantling", "down"),
    ],
    newTeam: [
        {
            playerId: "role9",
            espnId: null,
            name: "Jaxon Smith-Njigba",
            position: "WR",
            team: "SEA",
            games: 1,
        },
    ],
};

const who = (at, name) => ({
    playerId: String(at + 1),
    name,
    position: "RB",
    nflTeam: "DET",
    seasonPoints: 201.4 - at,
});
const NAMES = ["Kept Kimball", "Christopher Longlastname-Hyphenated", "Sam Sample", "Dee Fence"];
const HINDSIGHT = {
    season: "2025",
    teams: 12,
    rounds: 14,
    seat: 4,
    points: 2314.2,
    realPoints: 1900,
    place: 1,
    realPlace: 7,
    margin: 214,
    picks: Array.from({ length: 14 }, (_, i) => ({
        pickNo: i * 12 + 4,
        round: i + 1,
        kept: i === 0,
        real: who(i, NAMES[i % 4]),
        best: who(i % 3 ? i + 40 : i, NAMES[(i + (i % 3 ? 1 : 0)) % 4]),
    })),
};

const LONG = "Christopher Longlastname-Hyphenated";
const POSITIONS = ["QB", "RB", "WR", "TE"];

const RANKINGS = {
    week: 16,
    weeks: 1,
    projectionsAt: null,
    closed: null,
    players: Array.from({ length: 30 }, (_, i) => ({
        rank: i + 1,
        playerId: `p${i}`,
        name: NAMES[i % 4],
        position: POSITIONS[i % 4],
        team: CLUBS[i % 32],
        injury: i === 1 ? "Questionable" : null,
        opponent: CLUBS[(i + 1) % 32],
        home: i % 2 === 0,
        kickoff: null,
        state: "upcoming",
        points: 30 - i * 0.6,
        scored: null,
        move: i % 5 === 0 ? 3 : null,
    })),
};

const HANDCUFFS = {
    line: "Depth charts as of 24 December 2026.",
    teams: CLUBS.slice(0, 8).map((team, i) => ({
        team,
        name: i === 0 ? "Jacksonville Jaguars" : `Club ${team}`,
        logo: team.toLowerCase(),
        starter: NAMES[i % 4],
        backup: LONG,
        starterId: null,
        backupId: null,
        starterSleeperId: null,
        backupSleeperId: null,
    })),
};

const zone = (carries, targets) => ({
    carries,
    targets,
    catches: targets,
    touchdowns: 1,
    club: 10,
});
const NEAR_GOAL = {
    season: 2026,
    through: 15,
    rows: Array.from({ length: 12 }, (_, i) => ({
        playerId: String(i),
        espnId: null,
        name: NAMES[i % 4],
        position: POSITIONS[1 + (i % 3)],
        team: CLUBS[i % 32],
        inside20: zone(12 - i, i),
        inside10: zone(5, 2),
        inside5: zone(2, 1),
    })),
};

const figures = (points) => ({
    games: 15,
    plays: 62,
    pace: 30,
    passShare: 55,
    overExpected: 1.5,
    points,
    sacks: 2,
    wrShare: 60,
    teShare: 22,
    rbShare: 18,
    firstBackShare: 50,
});
const OFFENSES = {
    season: 2026,
    through: 15,
    lastSeason: 2025,
    teams: CLUBS.map((team, i) => ({
        team,
        season: figures(30 - i * 0.5),
        recent: figures(31 - i * 0.5),
        lastSeason: figures(17),
        sentence: i === 0 ? "Scores the most points a game, and passes more than most." : null,
    })),
};

const group = { cases: 412, back: [0.3, 0.55, 0.7, 0.75, 0.82, 0.85, 0.86, 0.87], again: 0.31 };
const TIME_OUT = {
    first: 2013,
    last: 2025,
    parts: [
        { part: "hamstring", label: "Hamstring" },
        { part: "knee", label: "Knee" },
    ],
    part: "hamstring",
    position: "ALL",
    everyone: group,
    offReserve: group,
    onReserve: { cases: 9, back: null, again: null },
    hurt: [{ playerId: "p1", name: LONG, position: "RB", team: "KC", injury: "Out", part: "knee" }],
};

const POOL = {
    season: 2026,
    status: "open",
    champion: null,
    clubs: CLUBS.slice(0, 14).map((team, i) => ({
        team,
        conference: i % 2 === 0 ? "AFC" : "NFC",
        seed: 1 + Math.floor(i / 2),
        out: false,
        gamesLeft: 2.4,
        divisional: 0.6,
        conferenceFinal: 0.4,
        superBowl: 0.182,
        champion: 0.07,
    })),
    players: Array.from({ length: 24 }, (_, i) => ({
        playerId: String(i + 1),
        name: NAMES[i % 4],
        position: POSITIONS[i % 4],
        team: CLUBS[i % 14],
        perGame: 24.6 - i,
        games: 8,
        gamesLeft: 2.4,
        expected: 59 - i * 2,
        injury: i === 1 ? "Questionable" : null,
        final: 0.182,
        out: false,
    })),
};

const BRACKET = JSON.parse(
    readFileSync(new URL("../fixtures/nfl-playoffs.json", import.meta.url), "utf8"),
);
const MINE = {
    failed: false,
    players: [{ name: LONG, position: "RB", team: "NE", leagues: ["Made-up league"] }],
};

/** Made-up numbers for every round: the widest things a cell holds (#2902 at twice the text). */
const cell = (position) => ({
    position,
    drafted: position === "TE" ? 7 : 65,
    top12: position === "TE" ? 5 : 30,
    top24: position === "TE" ? 7 : 52,
    top36: position === "TE" ? 7 : 56,
    best: [{ playerId: "1", name: "Made-up Player", team: "KC", year: 2025, place: 1 }],
    worst: [{ playerId: "2", name: "Other Player", team: null, year: 2024, place: null }],
});
const DRAFT_ROUNDS = {
    teams: 12,
    years: [2018, 2025],
    rounds: Array.from({ length: 15 }, (_, i) => ({
        round: i + 1,
        cells: ["RB", "WR", "QB", "TE"].map((position) => cell(position)),
    })),
};

/** Made-up headlines (#3107), about the players given, `hours` old. */
export const headline = (n, title, players, hours, now = Date.now()) => ({
    time: new Date(now - hours * 3_600_000).toISOString(),
    site: n % 2 ? "si.com" : "yardbarker.com",
    title,
    url: `https://${n % 2 ? "www.si.com" : "www.yardbarker.com"}/nfl/made-up-${n}`,
    players,
});
const headlines = () => {
    const men = ["Christopher Vanderlinden", "Amari Stonebridge", "Bo Kettering"];
    const list = Array.from({ length: 14 }, (_, n) => {
        const name = men[n % 3];
        const title =
            n % 2
                ? `${name} out for the season after a knee injury in the fourth quarter on Sunday, the club's head coach says before practice`
                : `${name} returns to practice`;
        const him = { playerId: String(n % 9), espnId: n, name, position: "RB", team: "JAX" };
        return headline(n, title, [him], 1 + n * 2);
    });
    return { lastRead: new Date().toISOString(), headlines: list, next: null };
};

/** By a pattern of the address, what answers it. */
export const NEWER = [
    [/\/api\/v1\/(.*\/)?streamers\?/, STREAMERS],
    [/\/api\/v1\/nfl\/outlook$/, OUTLOOK],
    [/\/api\/v1\/nfl\/roles$/, ROLES],
    [/\/api\/v1\/rewind\/sleeper\/555\/hindsight/, HINDSIGHT],
    [/\/api\/v1\/rankings\?/, RANKINGS],
    [/\/api\/v1\/handcuffs$/, HANDCUFFS],
    [/\/api\/v1\/near-goal/, NEAR_GOAL],
    [/\/api\/v1\/offenses/, OFFENSES],
    [/\/api\/v1\/time-out/, TIME_OUT],
    [/\/api\/v1\/playoff-pool/, POOL],
    [/\/api\/v1\/nfl\/playoffs$/, BRACKET],
    [/\/api\/v1\/nfl\/playoffs\/mine/, MINE],
    [/\/api\/v1\/grade$/, { season: "2026" }],
    [/\/api\/v1\/draft-rounds/, DRAFT_ROUNDS],
    [/\/api\/v1\/headlines/, headlines()],
];

/** The address of "Best possible draft" with a draft picked. */
export const HINDSIGHT_PATH = "/app/hindsight/?site=sleeper&draft=555&season=2025";

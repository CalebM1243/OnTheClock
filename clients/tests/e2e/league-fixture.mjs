// A made-up 12-team league's season (invented teams and players) for the League page's
// accessibility, phone-fit and chart checks: every tab's server answer, built from one
// seeded generator so runs are identical. `extremes: true` gives the same league with
// the values charts find hardest: very long team names, huge and tiny numbers, all of
// one sign, ties and a team with nothing at all.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { TRADES_CARD } from "./trades-fixture.mjs";

const NAMES = Object.values(TRADES_CARD.teamNames);
const LONG_NAMES = [
    "The Extraordinarily Long Team Name Club",
    "Gridiron Gurus of the Greater Metro Area",
    "Fourth and Long and Even Longer",
    "W",
    "The Blitzkrieg",
    "Hail Marys Full of Grace and Field Goals",
    "Bench Warmers Anonymous",
    "Red Zone Kings",
    "Punt Gods",
    "Dynasty Dreamers Who Never Wake Up",
    "Tackle Box",
    "Pocket Presence",
];
const PLAYERS = [
    ["Rivera Stone", "RB"],
    ["Marcus Dell", "WR"],
    ["Tyrell Hobbs", "WR"],
    ["Devon Pryce", "RB"],
    ["Aiden Cross", "QB"],
    ["Jamal Frost", "TE"],
    ["Colt Reyes", "WR"],
    ["Nate Okafor", "RB"],
    ["Silas Boone", "QB"],
    ["Eli Marsh", "WR"],
    ["Bartholomew Vanderhoeven-Fitzgerald", "WR"],
    ["Jo Li", "K"],
    ["Quincy Adeyemi", "TE"],
    ["Rafael Okonkwo", "RB"],
    ["Hollis Grant", "DEF"],
];
const TEAMS = 12;
const WEEKS = 14;
const ROUNDS = 15;

/** A small seeded random: the same numbers every run. */
function random(seed) {
    let s = seed >>> 0;
    return () => {
        s = (s * 1664525 + 1013904223) >>> 0;
        return s / 2 ** 32;
    };
}
const tenth = (x) => Math.round(x * 10) / 10;

function profiles(extremes, rnd) {
    const codes = [
        "trader",
        "trade_shark",
        "trade_victim",
        "wire_hawk",
        "sniper",
        "sharp_lineups",
        "sloppy_lineups",
        "regret",
    ];
    return Array.from({ length: TEAMS }, (_, i) => ({
        team: i + 1,
        badges: extremes && i === 0 ? codes : i < codes.length ? [codes[i]] : [],
        benchPoints: extremes && i === 1 ? 0 : tenth(150 + rnd() * 250),
        dropRegret:
            i % 3 === 0
                ? {
                      player: PLAYERS[(i + 10) % PLAYERS.length][0],
                      points: extremes ? 412.6 : tenth(40 + rnd() * 90),
                  }
                : null,
        hitRate: extremes && i === 2 ? null : extremes && i === 3 ? 1 : tenth(rnd()),
        lineupEfficiency: extremes && i === 2 ? null : tenth(0.8 + rnd() * 0.19),
        pickupHits: i,
        pickups: extremes && i === 4 ? 87 : i + 3,
        tradeNet: extremes ? (i === 0 ? 1234.5 : i === 1 ? -987.6 : 0) : tenth(rnd() * 80 - 40),
        trades: extremes && i === 0 ? 23 : i % 4,
        weeks: WEEKS,
    }));
}

/** One player of a costly week, as the page draws him: face, name and points. */
function swapped(i, points) {
    const [name, position] = PLAYERS[i];
    return { playerId: String(100 + i), name, position, team: "DET", points };
}

function regret(extremes, rnd) {
    const teams = Array.from({ length: TEAMS }, (_, i) => {
        const weeks = Array.from({ length: WEEKS }, (_, w) => {
            const actual = tenth(85 + rnd() * 60);
            const miss = extremes && i === 0 ? 95 : extremes && i === 1 ? 0 : tenth(rnd() * 25);
            return {
                week: w + 1,
                actual,
                best: tenth(actual + miss),
                regret: miss,
                opponent: ((i + w + 1) % TEAMS) + 1,
                lostWin: miss > 18,
            };
        });
        const actual = tenth(weeks.reduce((n, w) => n + w.actual, 0));
        const best = tenth(weeks.reduce((n, w) => n + w.best, 0));
        return {
            team: i + 1,
            actual,
            best,
            regret: tenth(best - actual),
            winsLost: weeks.filter((w) => w.lostWin).length,
            weeks,
        };
    }).sort((a, b) => b.regret - a.regret);
    return {
        weeks: WEEKS,
        opponentsKnown: true,
        teams,
        blunders: teams.slice(0, 5).map((t, n) => ({
            team: t.team,
            week: n + 2,
            regret: t.weeks[n + 1].regret,
            benched: [
                `${PLAYERS[n + 10][0]} ${extremes ? "48.9" : "24.1"}`,
                ...(extremes ? [`${PLAYERS[n][0]} 31.2`, `${PLAYERS[n + 1][0]} 17.0`] : []),
            ],
            started: [`${PLAYERS[n + 2][0]} 2.6`],
            benchedPlayers: [
                swapped(n + 10, extremes ? 48.9 : 24.1),
                ...(extremes ? [swapped(n, 31.2), swapped(n + 1, 17)] : []),
            ],
            startedPlayers: [swapped(n + 2, 2.6)],
            lostWin: t.weeks[n + 1].lostWin,
        })),
    };
}

function whatif(extremes, rnd) {
    const games = [];
    for (let week = 1; week <= WEEKS; week += 1)
        for (let g = 0; g < TEAMS / 2; g += 1) {
            const home = ((g + week) % TEAMS) + 1;
            const away = ((TEAMS - 1 - g + week) % TEAMS) + 1;
            games.push({
                week,
                home,
                away,
                homeScore: tenth(80 + rnd() * 70),
                awayScore: tenth(80 + rnd() * 70),
            });
        }
    const trades = TRADES_CARD.moves
        .filter((m) => m.kind === "trade")
        .map((m) => ({
            week: m.week,
            sides: m.sides.map((s) => ({ team: s.team, gets: s.gets, gives: s.gives })),
        }));
    const cells = [];
    trades.forEach((trade, index) => {
        for (const side of trade.sides)
            for (let week = trade.week; week <= WEEKS; week += 1) {
                const effect = extremes ? (index % 2 ? -60 : 60) : tenth(rnd() * 16 - 8);
                cells.push({
                    team: side.team,
                    week,
                    trades: [index],
                    effects: [0, effect],
                    extraTrades: [],
                    extraEffects: [],
                });
            }
    });
    return {
        teams: Array.from({ length: TEAMS }, (_, i) => i + 1),
        regularWeeks: WEEKS,
        playoffTeams: 6,
        trades,
        games,
        cells,
    };
}

/** The all-league team of the made-up league (issue #2312). */
function allLeague(extremes) {
    const names = extremes
        ? LONG_NAMES
        : [
              "Ace Alder",
              "Bo Birch",
              "Cal Cedar",
              "Dex Dunlap",
              "Eli Ember",
              "Finn Frost",
              "Gus Grove",
              "Hank Hale",
              "Ike Ivers",
              "Jett Juniper",
          ];
    const slots = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"];
    const one = (i, slot, points) => ({
        playerId: String(100 + i),
        name: names[i % names.length],
        position: slot === "FLEX" || slot === null ? "WR" : slot,
        team: "CHI",
        fantasyTeam: (i % 4) + 1,
        points: extremes ? points * 10 : points,
        weeks: 9,
        slot,
    });
    return {
        first: slots.map((slot, i) => one(i, slot, 240 - i * 9.3)),
        second: slots.map((slot, i) => one(i + 9, slot, 170 - i * 7.1)),
        pickup: one(18, null, 98.4),
        benched: one(19, null, 121.7),
        weeks: 10,
        over: false,
    };
}

/** The graded moves card with every view's data on it. */
export function transactionsCard(extremes = false) {
    const rnd = random(7);
    const card = globalThis.structuredClone(TRADES_CARD);
    if (extremes) {
        card.teamNames = Object.fromEntries(LONG_NAMES.map((n, i) => [String(i + 1), n]));
        card.teams = card.teams.map((t, i) => {
            const total =
                i === 0 ? 1234.5 : i === 1 ? -987.6 : i === 2 ? 0.1 : i === 3 ? 0 : t.total;
            return { ...t, total, trades: total, waivers: 0 };
        });
        for (const move of card.moves)
            for (const side of move.sides) {
                side.trail = side.trail.map((x, i) =>
                    side.team === 1 ? x * 40 : side.team === 2 ? -i * 70 : x,
                );
                side.gain = side.trail[side.trail.length - 1];
            }
    }
    return {
        ...card,
        profiles: profiles(extremes, rnd),
        regret: regret(extremes, rnd),
        whatif: whatif(extremes, rnd),
        luck: luck(extremes, rnd),
        allLeague: allLeague(extremes),
    };
}

/** "Lately" on Trades and pickups: every kind of move, over a few days. */
export function leagueActivity(extremes = false) {
    const ago = (hours) => new Date(Date.now() - hours * 3_600_000).toISOString();
    const player = (n) => ({
        playerId: String(9000 + n),
        name: extremes ? "W".repeat(40) : PLAYERS[n][0],
        position: PLAYERS[n][1],
        team: "KC",
    });
    const side = (team, gets = [], gives = [], picks = [], money = 0) => ({
        team,
        gets: gets.map(player),
        gives: gives.map(player),
        picks,
        money,
    });
    const move = (kind, hours, paid, ...sides) => ({
        kind,
        week: 10,
        at: ago(hours),
        paid,
        sides,
    });
    const pick = { season: "2027", round: 2, fromTeam: 3 };
    return {
        moves: [
            move("claim", 2, extremes ? 1000 : 12, side(1, [1], [2])),
            move("drop", 5, null, side(2, [], [3])),
            move("trade", 30, null, side(3, [4], [5]), side(4, [5], [4], [pick], 15)),
            move("free_agent", 50, null, side(5, [6])),
            move("commissioner", 80, null, side(6, [7], [8])),
            move("free_agent", 120, null, side(7, [9], [10])),
            move("free_agent", 160, null, side(8, [11], [12])),
            move("free_agent", 200, null, side(1, [13], [14])),
        ],
    };
}

/** This season's draft graded against what the players scored. */
export function draftReport(extremes = false) {
    const rnd = random(11);
    const names = extremes ? LONG_NAMES : NAMES;
    const picks = [];
    for (let round = 1; round <= ROUNDS; round += 1)
        for (let k = 0; k < TEAMS; k += 1) {
            const seat = round % 2 ? k + 1 : TEAMS - k;
            const pickNo = (round - 1) * TEAMS + k + 1;
            const expected = tenth(Math.max(5, 260 * Math.exp(-pickNo / 45)));
            const swing =
                extremes && pickNo === 1
                    ? 900
                    : extremes && pickNo === 2
                      ? -expected
                      : tenth((rnd() - 0.45) * expected * 1.6);
            const value = tenth(Math.max(0, expected + swing));
            const [name, position] = PLAYERS[(pickNo * 7) % PLAYERS.length];
            picks.push({
                pickNo,
                slot: pickNo,
                round,
                team: seat,
                club: "DET",
                name: `${name}${pickNo > PLAYERS.length ? ` ${pickNo}` : ""}`,
                position,
                amount: null,
                keeper: pickNo === 30,
                value,
                expected,
                over: tenth(value - expected),
                playerId: String(pickNo),
            });
        }
    const teamDrafts = Array.from({ length: TEAMS }, (_, i) => {
        const mine = picks.filter((p) => p.team === i + 1);
        const sorted = [...mine].sort((a, b) => b.over - a.over);
        return {
            team: i + 1,
            picks: mine.length,
            value: tenth(mine.reduce((n, p) => n + p.value, 0)),
            over: tenth(mine.reduce((n, p) => n + p.over, 0)),
            grade: "",
            rank: 0,
            best: sorted[0],
            worst: sorted[sorted.length - 1],
        };
    })
        .sort((a, b) => b.over - a.over)
        .map((t, i) => ({
            ...t,
            rank: i + 1,
            grade: ["A+", "A", "A-", "B+", "B", "B", "B-", "C+", "C", "C-", "D", "F"][i],
        }));
    const byOver = [...picks].sort((a, b) => b.over - a.over);
    return {
        kind: "snake",
        teams: TEAMS,
        weeksGraded: WEEKS,
        readAt: "2026-12-16T01:00:00Z",
        myTeam: 12,
        teamNames: Object.fromEntries(names.map((n, i) => [String(i + 1), n])),
        picks,
        curve: picks.map((p) => ({ slot: p.pickNo, expected: p.expected })),
        teamDrafts,
        steals: byOver.slice(0, 5),
        busts: byOver.slice(-5).reverse(),
        roundBests: Array.from({ length: ROUNDS }, (_, r) => ({
            round: r + 1,
            best: [...picks.filter((p) => p.round === r + 1)].sort((a, b) => b.over - a.over)[0],
        })),
    };
}

/** The NFL's week: one game on, one still to come, one over. Made up. */
export function nflGames() {
    const game = (away, home, over) => ({
        ...{ away, home, kickoff: "2026-12-20T18:00:00Z", state: "before", channel: "FOX" },
        ...{ awayScore: null, homeScore: null, time: null, ball: null, redZone: false },
        ...{ awayRecord: "8-6", homeRecord: "4-9-1" },
        ...over,
    });
    return {
        week: lineupAdvice().week,
        scores: true,
        asOf: null,
        games: [
            game("KC", "BUF", {
                ...{ state: "on", awayScore: 17, homeScore: 24, time: "Q3 4:12" },
                ...{ ball: "KC", redZone: true },
            }),
            game("PHI", "DAL", { kickoff: "2026-12-20T21:25:00Z", channel: "CBS" }),
            game("SF", "SEA", { state: "over", awayScore: 31, homeScore: 13 }),
        ],
    };
}

/** Everyone hurt in the league. Made up. */
export function whoIsHurt(extremes) {
    const long = extremes ? "Bartholomew Featherstonehaugh-Vanderbilt" : "Cy Catch";
    const one = (playerId, name, group, more) => ({
        ...{ playerId, name, group, position: "WR", team: "BUF", injury: "Questionable" },
        ...{ bodyPart: "Hamstring", owner: null, starter: false, played: false, bye: false },
        ...{ kickoff: new Date(Date.now() + 2 * 864e5).toISOString(), handcuff: null },
        ...more,
    });
    const days = ["none", "limited", "later"];
    const practice = {
        published: new Date(Date.now() - 36e5).toISOString(),
        days: days.map((mark, i) => ({ day: `2026-11-0${4 + i}`, mark })),
    };
    const backup = { name: "Dee Deep", status: "free", owner: null };
    return {
        ...{ week: WEEKS + 1, opponent: "Gridiron Gang", espnReadAt: null },
        readAt: new Date(Date.now() - 36e5).toISOString(),
        players: [
            one("4034", "Al Arm", "mine", {
                position: "QB",
                injury: "Out",
                starter: true,
                practice,
            }),
            one("6794", long, "mine", { position: "RB", handcuff: backup }),
            one("4046", "Bo Back", "opponent", { owner: "Gridiron Gang", played: true }),
            one("4984", "Eli Edge", "others", { owner: "Sunday Scaries", injury: "IR" }),
            one("7564", "Flo Fast", "free", { bodyPart: null, injury: "Sus" }),
        ],
    };
}

/** What every defense has given up, by position. Made up. */
export function allowedByDefense() {
    const clubs = (
        "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC " +
        "LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS"
    ).split(" ");
    const usual = { QB: 18, RB: 22, WR: 33, TE: 11, K: 8 };
    const opponents = {};
    for (let i = 0; i + 1 < clubs.length; i += 2) {
        opponents[clubs[i]] = clubs[i + 1];
        opponents[clubs[i + 1]] = clubs[i];
    }
    const positions = Object.entries(usual).map(([position, points], row) => {
        const defenses = clubs.map((team, i) => {
            const place = ((i * (row * 2 + 3)) % clubs.length) + 1;
            const perGame = tenth(points * (1.4 - place / 45));
            return { team, games: WEEKS, perGame, place, recent: tenth(perGame + (i % 5) - 2) };
        });
        return { position, defenses: defenses.sort((a, b) => a.place - b.place) };
    });
    return {
        ...{ unread: false, early: false, weeks: WEEKS, missing: [], week: WEEKS + 1 },
        ...{ opponents, positions },
    };
}

/** One game's players, both clubs: a long name among them, and one without points. */
export function nflBox() {
    const one = (playerId, name, position, line, points) => ({
        ...{ playerId, name, position, line, points },
    });
    const groups = (n) => [
        {
            key: "passing",
            players: [one(`q${n}`, "Alex Quarter", "QB", "20/30 pass, 250 yds, 2 TD", 18.4)],
        },
        {
            key: "receiving",
            players: [
                one(`w${n}`, "Maximiliano Vanderschoot-Abernathy", "WR", "7 rec, 92 yds", 22.2),
                one(`t${n}`, "Sam Block", "TE", "1 rec, 3 yds", null),
            ],
        },
    ];
    return {
        week: lineupAdvice().week,
        game: nflGames().games[0],
        previous: "DAL",
        following: "SEA",
        scoring: "league",
        kind: "played",
        read: true,
        asOf: "2026-12-20T19:30:00Z",
        clubs: [
            { team: "KC", groups: groups(1) },
            { team: "BUF", groups: groups(2) },
        ],
    };
}

/** Where each team stands at each position: every place used once. */
export function strengths() {
    const usual = { QB: 18, RB: 31, WR: 34, TE: 9, K: 8, DEF: 7 };
    const teams = Array.from({ length: TEAMS }, (_, i) => ({
        team: i + 1,
        positions: Object.entries(usual).map(([position, points], row) => {
            const place = ((i * (row * 2 + 1) + row) % TEAMS) + 1;
            return { position, points: tenth(points * (1.25 - place / (TEAMS * 2))), place };
        }),
    }));
    return { week: WEEKS + 1, weeks: 14 - WEEKS, teams };
}

/** This week's power rankings with how each team moved. */
export function powerRankings(extremes = false) {
    const rnd = random(13);
    const names = extremes ? LONG_NAMES : NAMES;
    const order = Array.from({ length: TEAMS }, (_, i) => i).sort(() => rnd() - 0.5);
    return {
        week: WEEKS,
        leagueAveragePoints: 112.4,
        leagueRecentPoints: 115.8,
        includesPlayoffs: false,
        myTeam: 4,
        readAt: "2026-12-16T01:00:00Z",
        teams: order.map((i, r) => {
            const history = Array.from({ length: WEEKS }, (_, w) =>
                extremes && i === 0
                    ? w % 2
                        ? 1
                        : TEAMS
                    : Math.max(
                          1,
                          Math.min(TEAMS, r + 1 + Math.round((rnd() - 0.5) * 6 * (1 - w / WEEKS))),
                      ),
            );
            history[WEEKS - 1] = r + 1;
            const previous = history[WEEKS - 2];
            return {
                team: i + 1,
                name: names[i],
                rank: r + 1,
                previousRank: extremes && r === 3 ? null : previous,
                movement: extremes && r === 3 ? 0 : previous - (r + 1),
                rating: tenth(1 - r / TEAMS),
                allPlayWins: extremes && r === 0 ? 154 : Math.round((TEAMS - 1 - r) * WEEKS * 0.9),
                allPlayGames: (TEAMS - 1) * WEEKS,
                averagePoints: extremes && r === 0 ? 1234.5 : tenth(130 - r * 3 + rnd() * 4),
                recentPoints: extremes && r === TEAMS - 1 ? 0 : tenth(128 - r * 2.5 + rnd() * 10),
                streak:
                    extremes && r === 0
                        ? 14
                        : extremes && r === TEAMS - 1
                          ? -14
                          : Math.round((rnd() - 0.5) * 6),
                history,
                blurb:
                    extremes && r < 2
                        ? "Has won every single week by an enormous margin and keeps climbing the all-play table while the rest of the league watches from far below."
                        : `${["Still on top at 131.2 points a game", "Climbs 1 spot", "3 straight weeks above the league median"][r] ?? "Holds at 118.4 points a game"}, ${tenth(Math.abs(12 - r * 2.3))} points a week ${r < 6 ? "above" : "below"} average over the last 3 weeks.`,
            };
        }),
    };
}

/** The Waivers tab's moves (Sleeper), with a full roster and trending list. */
export function waiverAdvice() {
    const player = (i, extra = {}) => ({
        playerId: String(i + 1),
        name: PLAYERS[i % PLAYERS.length][0],
        position: PLAYERS[i % PLAYERS.length][1],
        team: "KC",
        injury: null,
        updatedAt: "2026-12-15T16:00:00Z",
        perGame: tenth(6 + i),
        projected: tenth(7 + i),
        ...extra,
    });
    return {
        week: 15,
        budgetLeft: 74,
        newsWindow: "waivers",
        refreshSeconds: 900,
        projectionsAt: "2026-12-15T16:00:00Z",
        starters: ["1", "2", "3", "4", "5"],
        roster: Array.from({ length: 15 }, (_, i) =>
            player(
                i,
                i === 6 ? { injury: "Out", team: null } : { shown: { projected: tenth(8 + i) } },
            ),
        ),
        moves: [0, 1, 2]
            .map((i) => ({
                add: player(i + 20),
                drop: player(i + 10),
                bid: [12, 3, 0][i],
                gain: [8.25, 3.4, 0.6][i],
                overLimit: null,
                toIr: null,
                fromNextWeek: i === 2,
                weeks: 3,
                ...(i === 0 ? { addable: "claim", claimRuns: "2026-12-16T08:00:00Z" } : {}),
                ...(i === 2 ? { fills: "TE" } : {}),
            }))
            .map((move, i) => (i === 1 ? { ...move, drop: null, toIr: player(7) } : move)),
        irReturns: [{ player: player(13), drop: player(12), toIr: null, noRoom: false }],
        trendingAt: "2026-12-15T17:30:00Z",
        trending: [0, 1, 2, 3].map((i) => ({
            player: player(i + 30),
            adds: [12345, 4300, 900, 12][i],
            gain: [4.5, 2.1, 1.2, 0][i],
            worthClaim: i < 2,
            overLimit: null,
            drop: i < 2 ? player(i + 10) : null,
            toIr: null,
        })),
    };
}

/** The free players to browse on Waivers: a few of each position, or one position's. The
 * first would help and needs a drop, the second is not worth a claim yet, the rest don't help. */
export function freePlayers(position = null) {
    const all = PLAYERS.map(([name, at], i) => ({
        player: {
            playerId: String(i + 40),
            name,
            position: at,
            team: "KC",
            injury: null,
            updatedAt: "2026-12-15T16:00:00Z",
            perGame: tenth(6 + i),
            projected: tenth(7 + i),
            counted: null,
            averaged: false,
            statusChanged: false,
        },
        meets: { opponent: "DAL", home: i % 2 === 0 },
        thisWeek: tenth(7 + i),
        // Another order than this week's: whoever is best now isn't best over three weeks.
        ahead: tenth(3 * (7 + i) - (i % 3) * 14),
        addable: i === 0 ? "claim" : "now",
        gain: null,
        drop: null,
        toIr: null,
        clearsFloor: null,
        kickoff: null,
        state: "unknown",
        // Not every player is on Sleeper's list.
        ...(i % 4 === 3 ? {} : { owned: (62 + i * 17) % 64, started: (i * 7) % 40 }),
    }));
    const players = all.filter((row) => position === null || row.player.position === position);
    const drop = { ...all[1].player, playerId: "11" };
    if (players[0]) players[0] = { ...players[0], gain: 3.4, drop, clearsFloor: true };
    if (players[1]) players[1] = { ...players[1], gain: 0.3, drop, clearsFloor: false };
    return {
        week: 15,
        weeks: 3,
        position,
        players,
        positions: ["QB", "RB", "WR", "TE", "K", "DEF"].filter((at) =>
            all.some((row) => row.player.position === at),
        ),
        projectionsAt: "2026-12-15T16:00:00Z",
        inPlay: false,
    };
}

/** Three followed players for "Players you follow": one free, one on waivers, one on a team
 * with a long name. */
export function followedPlayers() {
    const [first, second, third] = freePlayers().players;
    const row = (from, name, over) => ({
        player: { ...from.player, playerId: `f${from.player.playerId}`, name },
        listed: true,
        status: "free",
        owner: null,
        addable: "now",
        thisWeek: from.thisWeek,
        ahead: from.ahead,
        ...over,
    });
    return {
        week: 15,
        weeks: 3,
        players: [
            row(first, "Odell Varga", {
                status: "taken",
                owner: "The Longshot Society of Upper Creek",
                addable: null,
            }),
            row(second, "Percival Lindqvist-Okoye", {
                addable: "claim",
                claimRuns: "2099-12-16T09:00:00Z",
            }),
            row(third, "Sam Ortega", {}),
        ],
        projectionsAt: "2026-12-15T16:00:00Z",
    };
}

/** What became of the claims of Wednesday 16 December's run: one won, one lost, long names. */
export function claimResults() {
    const player = (playerId, name, position, team) => ({ playerId, name, position, team });
    return {
        ranAt: "2026-12-16T08:00:00Z",
        until: "2026-12-17T20:00:00Z",
        claims: [
            {
                player: player("11", "Marquez Valdes-Scantling", "WR", "KC"),
                won: true,
                bid: 11,
                dropped: player("12", "Equanimeous St. Brown", "WR", "NO"),
                winner: null,
                winnerBid: null,
            },
            {
                player: player("KC", "Kansas City Chiefs", "DEF", "KC"),
                won: false,
                bid: 5,
                dropped: null,
                winner: "The Longest Named Team In The County",
                winnerBid: 14,
            },
        ],
    };
}

/** A Sleeper keeper league read from the platform, and the keeper plan for it. */
export function keeperLeague() {
    return {
        league: {
            teams: 12,
            lineup: "1qb",
            scoring: "half",
            bench: 6,
            flex: 1,
            tePremium: 0,
            kicker: true,
            draftType: "snake",
            reversalRound: 0,
            slot: 4,
            passTd: 4,
            budget: 200,
            maxKeepers: 2,
        },
        players: PLAYERS.slice(0, 8).map(([name, position], i) => ({
            playerId: String(i + 1),
            name,
            position,
            team: "KC",
            points: tenth(280 - i * 22),
            round: i + 2,
            price: null,
            draftDate: null,
            drafted: true,
        })),
        costSeason: "2026",
        roundsEarlier: 1,
    };
}
export function keeperPlan(extremes = false) {
    const options = PLAYERS.slice(0, 8).map(([name, position], i) => {
        const surplus = extremes ? [612.4, -480.2, 0, 0.1, 55, -3, 12, 1][i] : tenth(110 - i * 28);
        return {
            playerId: String(i + 1),
            name,
            position,
            nflTeam: i === 6 ? null : "KC",
            round: i === 5 ? 15 : i + 1,
            price: null,
            points: tenth(280 - i * 22),
            value: tenth(160 - i * 15),
            alternative: tenth(60 - i * 4),
            surplus,
            chanceThere: i === 2 ? null : tenth(i / 8),
            pickNo: i === 2 ? null : 4 + i * 12,
            keep: i < 2,
            gain: surplus > 0 ? surplus : 0,
        };
    });
    return {
        unit: "points",
        options,
        best: { players: ["1", "2"], gain: extremes ? 1092.6 : 192 },
        others: [
            { players: ["1", "3"], gain: 170 },
            { players: ["2", "3"], gain: 140.5 },
        ],
        leftOut: extremes ? ["Somebody Unknown", "Another Unmatched Name"] : [],
        season: "2027",
        source: "sleeper",
        standsInFor: null,
        unread: false,
        research: false,
        rounds: 15,
    };
}

/** A practice draft in round 4 with the user on the clock. */
export function practiceState() {
    const recent = Array.from({ length: 10 }, (_, i) => {
        const pickNo = 38 - i;
        const [name, position] = PLAYERS[pickNo % PLAYERS.length];
        return {
            pickNo,
            round: Math.ceil(pickNo / TEAMS),
            team: NAMES[(pickNo - 1) % TEAMS],
            isYou: (pickNo - 1) % TEAMS === 3,
            name,
            position,
        };
    });
    return {
        draftId: `practice-${"ab12".repeat(8)}`,
        auction: null,
        slot: 4,
        managerId: "m4",
        teams: TEAMS,
        rounds: ROUNDS,
        picksMade: 38,
        totalPicks: TEAMS * ROUNDS,
        complete: false,
        yourTurn: true,
        clock: { pickNo: 39, round: 4, roundPick: 3, slot: 4, managerId: "m4" },
        clockTeam: "You",
        recent,
        mine: [4, 21, 28].map((pickNo, i) => ({
            pickNo,
            round: i + 1,
            team: "You",
            isYou: true,
            name: PLAYERS[i + 2][0],
            position: PLAYERS[i + 2][1],
        })),
        leaguemates: NAMES.map((name, i) => ({ name, slot: i + 1 })),
        notes: ["Every computer seat starts from the average drafter."],
    };
}
export function practicePlayers() {
    return {
        players: PLAYERS.map(([name, position], i) => ({
            playerId: String(100 + i),
            name,
            position,
            nflTeam: i === 3 ? null : "KC",
            adp: tenth(39 + i * 1.7),
        })),
    };
}

/** Each team's record against what its scores earned, week by week. */
function luck(extremes, rnd) {
    const weeks = Array.from({ length: WEEKS }, (_, w) => w + 1);
    return {
        weeks,
        teams: Array.from({ length: TEAMS }, (_, i) => {
            const end = extremes
                ? ([9.5, -9.5, 0, 0, 0.1][i] ?? tenth(rnd() * 4 - 2))
                : tenth(rnd() * 5 - 2.5);
            const wins = Math.max(0, Math.min(WEEKS, Math.round(7 + end / 2 + rnd() * 2)));
            return {
                team: i + 1,
                wins,
                losses: WEEKS - wins,
                ties: 0,
                allPlayWins: Math.round(wins * 11 - end * 11),
                allPlayLosses: Math.round((WEEKS - wins) * 11 + end * 11),
                allPlayTies: 0,
                expectedWins: tenth(wins - end),
                luck: end,
                pointsFor: tenth(1500 + rnd() * 400),
                pointsAgainst: tenth(1500 + rnd() * 400),
                byWeek: weeks.map((w) => tenth((end * w) / WEEKS)),
            };
        }).sort((a, b) => b.luck - a.luck),
    };
}

/** Three weeks still to play: every team meets another in each. */
function gamesAhead(extremes) {
    return [1, 2, 3].flatMap((later) =>
        Array.from({ length: TEAMS / 2 }, (_, i) => {
            const [team, opponent] = [i + 1, ((i + later) % (TEAMS / 2)) + TEAMS / 2 + 1];
            const chance = extremes && i === 3 ? 1 : 0.35 + i * 0.06;
            const week = WEEKS + later;
            return [
                { week, team, opponent, chance },
                {
                    week,
                    team: opponent,
                    opponent: team,
                    chance: Math.round((1 - chance) * 100) / 100,
                },
            ];
        }).flat(),
    );
}

/** Playoff and title odds after each week, with the biggest swings. */
/** A team's chance of each place: most around its own, a sure thing for the ends. */
function finishing(at, extremes) {
    const weights = Array.from({ length: TEAMS }, (_, place) =>
        extremes && (at === 0 || at === TEAMS - 1)
            ? Number(place === at)
            : Math.exp(-((place - at) ** 2) / 6),
    );
    const total = weights.reduce((sum, w) => sum + w, 0);
    return weights.map((w) => Math.round((w / total) * 1000) / 1000);
}

export function playoffOdds(extremes = false) {
    const rnd = random(17);
    const weeks = Array.from({ length: WEEKS }, (_, w) => w + 1);
    const teams = Array.from({ length: TEAMS }, (_, i) => {
        const goal = extremes ? (i < 6 ? 1 : 0) : 1 - i / (TEAMS - 1);
        const playoffs = weeks
            .map((w) => {
                const t = w / WEEKS;
                return (
                    Math.round((0.5 * (1 - t) + goal * t + (rnd() - 0.5) * 0.1 * (1 - t)) * 1000) /
                    1000
                );
            })
            .map((p) => Math.min(1, Math.max(0, p)));
        return {
            team: i + 1,
            playoffs,
            title: playoffs.map(
                (p) => Math.round(p * (extremes && i === 0 ? 1 : 0.18) * 1000) / 1000,
            ),
            places: finishing(i, extremes),
        };
    });
    return {
        weeks,
        playoffTeams: 6,
        regularWeeks: WEEKS + 3,
        inSeason: true,
        medianGame: extremes,
        ahead: gamesAhead(extremes),
        mine: 4,
        teamNames: Object.fromEntries(
            (extremes ? LONG_NAMES : NAMES).map((n, i) => [String(i + 1), n]),
        ),
        readAt: "2026-12-16T01:00:00Z",
        teams,
        swings: [
            { team: 4, week: 6, change: extremes ? -0.99 : -0.31 },
            { team: 2, week: 9, change: 0.27 },
            { team: 7, week: 3, change: -0.18 },
        ],
    };
}

/** One side of a drawn bracket's game (issue #2037). */
const side = (team, seed, extra) => ({
    team,
    seed,
    points: null,
    chance: null,
    either: [],
    ...extra,
});
const waiting = (either) => side(null, null, { either });
const match = (a, b, winner = null) => ({ a, b, winner });
const round = (name, weeks, games, extra) => ({
    name,
    weeks,
    games,
    weeksPlayed: 0,
    current: false,
    ...extra,
});

/** Six teams: two byes, the quarterfinals played, the semifinals open. */
function drawnRounds(extremes) {
    const played = (team, seed, points) => side(team, seed, { points });
    return [
        round(
            "quarterfinals",
            [15],
            [
                match(side(4, 1), null, 4),
                match(played(9, 4, 128.4), played(1, 5, 101.2), 9),
                match(side(2, 2), null, 2),
                match(played(6, 3, 117.62), played(7, 6, 117.58), 6),
            ],
            { weeksPlayed: 1 },
        ),
        round(
            "semifinals",
            [16],
            [
                match(
                    side(4, 1, { chance: extremes ? 0.999 : 0.62 }),
                    side(9, 4, { chance: extremes ? 0.001 : 0.38 }),
                ),
                match(side(2, 2, { chance: 0.55 }), side(6, 3, { chance: 0.45 })),
            ],
            { current: true },
        ),
        round("final", [17], [match(waiting([4, 9]), waiting([2, 6]))]),
    ];
}

/** The same bracket played to the end: 9 won the title. */
function finishedRounds(extremes) {
    const [first, semis] = drawnRounds(extremes);
    const played = (team, seed, points) => side(team, seed, { points });
    return [
        first,
        {
            ...semis,
            current: false,
            weeksPlayed: 1,
            games: [
                match(played(4, 1, 108.3), played(9, 4, 131.9), 9),
                match(played(2, 2, 122.0), played(6, 3, 96.4), 2),
            ],
        },
        round("final", [17], [match(played(2, 2, 104.7), played(9, 4, 140.1), 9)], {
            weeksPlayed: 1,
        }),
    ];
}

/** The same league once its playoffs have started: semifinals, two teams on a bye,
 * a team out in the quarterfinals, the rest missed. */
export function playoffOddsInPlayoffs(extremes = false) {
    const base = playoffOdds(extremes);
    const row = (team, extra) => ({
        team,
        title: 0,
        state: "in",
        outRound: null,
        opponent: null,
        winThis: null,
        projected: null,
        holes: [],
        titleIfFilled: null,
        ...extra,
    });
    return {
        ...base,
        inSeason: false,
        regularWeeks: WEEKS,
        ahead: [],
        bracket: {
            round: "semifinals",
            week: 16,
            basis: "points",
            readAt: "2026-12-23T00:00:00Z",
            twoWeek: false,
            note: null,
            caveats: extremes ? ["rebuilt from the seeds", "ESPN brackets are untested"] : [],
            reseed: false,
            rounds: drawnRounds(extremes),
            teams: [
                row(4, {
                    title: 0.38,
                    opponent: 9,
                    winThis: extremes ? 0.999 : 0.62,
                    projected: 131,
                }),
                row(9, {
                    title: 0.17,
                    opponent: 4,
                    winThis: extremes ? 0.001 : 0.38,
                    projected: 119,
                }),
                row(2, { title: 0.27, opponent: 6, winThis: 0.55, projected: 124 }),
                row(6, { title: 0.18, opponent: 2, winThis: 0.45, projected: 121 }),
                row(1, { state: "out", outRound: "quarterfinals" }),
                row(7, { state: "out", outRound: "quarterfinals" }),
                row(3, { state: "out", outRound: null }),
            ],
        },
    };
}

/** The same league with its title won: yours went out in the semifinals. */
export function playoffOddsOver(extremes = false) {
    const base = playoffOddsInPlayoffs(extremes);
    const ends = { 9: ["champion", null], 2: ["out", "final"], 4: ["out", "semifinals"] };
    const teams = base.bracket.teams.map((row) => {
        const [state, outRound] = ends[row.team] ?? ["out", row.outRound];
        return { ...row, title: state === "champion" ? 1 : 0, state, outRound, opponent: null };
    });
    const rounds = finishedRounds(extremes);
    return { ...base, bracket: { ...base.bracket, round: "done", week: null, teams, rounds } };
}

/** Head-to-head records of every pair of teams, with the names managers gave the teams
 * (very long ones in the extremes league, and an emoji one). */
export function injuryLuck(extremes = false) {
    const names = extremes ? [...LONG_NAMES.slice(0, TEAMS - 1), "🏈🏈🏈 Gridiron 🏈🏈🏈"] : NAMES;
    const hurt = (id, name, weeks, points) => ({
        playerId: id,
        name: extremes ? "W".repeat(40) : name,
        position: "RB",
        team: "KC",
        weeks,
        points,
    });
    const teams = names.slice(0, TEAMS).map((name, i) => ({
        team: i + 1,
        name,
        points: (TEAMS - i - 1) * 14.6,
        place: i + 1,
        players: i === TEAMS - 1 ? [] : [hurt("4034", "Christian McCaffrey", [3, 5, 6], 40.2)],
        tooFew: i === 1 ? [hurt("96", "Aaron Rodgers", [2], 0)] : [],
        byWeek: {},
    }));
    return {
        season: 2026,
        teams,
        weeks: Array.from({ length: 14 }, (_, i) => i + 1),
        missingWeeks: [],
        worst: { team: 1, week: 3, points: 41.5 },
        matched: 190,
        unmatched: 3,
        mine: 2,
    };
}

export function rivalGames() {
    const meeting = (season, week, points, rivalPoints) => ({ season, week, points, rivalPoints });
    return {
        games: [
            meeting(2026, 9, 152.34, 80.1),
            meeting(2026, 4, 90, 91.02),
            meeting(2025, 4, 101, 101),
            meeting(2025, 1, 70.5, 130.26),
        ],
        seasons: 2,
    };
}

export function rivalries(extremes = false) {
    const teams = Array.from({ length: TEAMS }, (_, i) => i + 1);
    const names = extremes ? [...LONG_NAMES.slice(0, TEAMS - 1), "🏈🏈🏈 Gridiron 🏈🏈🏈"] : NAMES;
    const pairs = [];
    for (const a of teams)
        for (const b of teams)
            if (a < b) {
                const winsA = (a * 3 + b) % 5;
                const winsB = (a + b * 2) % 4;
                pairs.push({
                    teamA: a,
                    teamB: b,
                    winsA,
                    winsB,
                    ties: 0,
                    pointsA: winsA * 110.5,
                    pointsB: winsB * 104.5,
                    streak: winsA > winsB ? 2 : -1,
                });
            }
    const game = (season, week, teamA, teamB, pointsA, pointsB) => ({
        season,
        week,
        teamA,
        teamB,
        pointsA,
        pointsB,
        margin: Math.abs(pointsA - pointsB),
    });
    return {
        teams,
        pairs,
        closest: [game(2026, 4, 1, 2, 99, 99.5), game(2025, 7, 3, 12, 110, 110.9)],
        blowouts: [game(2026, 2, 12, 1, 150, 60), game(2025, 9, 2, 11, 140.2, 70)],
        games: 120,
        seasons: 2,
        leftOut: 0,
        myTeam: 4,
        teamNames: Object.fromEntries(names.map((n, i) => [String(i + 1), n])),
        readAt: null,
    };
}

/** Champions, all-time records and the best and worst of them, with the same names. */
/** The dates card: the draft past, the deadline this week, the rest to come. */
function seasonDates(extremes) {
    const days = (n) => new Date(Date.now() + n * 864e5).toISOString();
    const date = (key, label, more) => ({
        ...{ key, label, at: null, firstWeek: null, lastWeek: null, weekEnds: null, note: null },
        ...more,
    });
    const week = (key, label, lastWeek, n) => date(key, label, { lastWeek, weekEnds: days(n) });
    return {
        season: 2026,
        leagueName: extremes
            ? "The Longest League Name Anyone Would Ever Type Here"
            : "Sunday Club",
        dates: [
            date("draft", "Draft", { at: days(-70) }),
            date("pickups", "Pickups are decided", { note: "Wednesdays, early in the morning" }),
            week("deadline", "Trade deadline", 11, 6),
            week("regular_end", "Regular season ends", 14, 27),
            date("playoffs-1", "Playoffs, round 1", {
                firstWeek: 15,
                lastWeek: 16,
                weekEnds: days(41),
            }),
            week("final", "Championship", 17, 48),
        ],
    };
}

export function leagueRules(extremes = false) {
    const row = (label, value) => ({ label, value });
    const long = extremes ? "bonus_punt_return_yd_50p" : "punt_yd_avg_50p";
    return {
        ...seasonDates(extremes),
        different: [
            "Tight ends get 0.5 points extra for a catch.",
            "Two quarterbacks can start.",
            "A passing touchdown is worth 6 points.",
        ],
        groups: [
            {
                title: "Lineup",
                closed: false,
                rows: [
                    row("Quarterback", "1"),
                    row("Running back", "2"),
                    row("Wide receiver", "2"),
                    row("Super flex (QB, RB, WR or TE)", "1"),
                    row("Bench", "6"),
                ],
            },
            {
                title: "Passing",
                closed: false,
                rows: [
                    row("Passing yards", "1 point for each 25 passing yards"),
                    row("Passing touchdown", "6 points"),
                    row("Interception thrown", "-2 points"),
                ],
            },
            {
                title: "Defense",
                closed: false,
                rows: [
                    row("Sack", "1 point"),
                    row(
                        "By points allowed",
                        "0: 10, 1 to 6: 7, 7 to 13: 4, 14 to 20: 1, 21 to 27: 0, 35 or more: -4",
                    ),
                ],
            },
            { title: "Defenders", closed: true, rows: [row("Solo tackle", "1.5 points")] },
            { title: "Other", closed: false, rows: [row(long, "2 points")] },
            {
                title: "Season",
                closed: false,
                rows: [row("Playoffs start", "Week 15"), row("Playoff teams", "6")],
            },
        ],
        partial: false,
        bestBall: false,
        readAt: null,
    };
}

export function history(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const record = (team, wins, losses, season = null) => ({
        team,
        wins,
        losses,
        ties: team === 4 ? 1 : 0,
        pointsPerGame: 90 + wins / 2,
        seasons: season === null ? 6 : 1,
        season,
    });
    return {
        champions: [
            { season: 2025, team: 4, former: false },
            { season: 2024, team: 1, former: false },
            { season: 2023, team: null, former: true },
            { season: 2022, team: null, former: false },
        ],
        records: Array.from({ length: TEAMS }, (_, i) => record(i + 1, 52 - i * 3, 28 + i * 3)),
        best: record(1, 13, 1, 2024),
        worst: record(TEAMS, 2, 12, 2023),
        winningRun: { team: 1, season: 2024, games: 9 },
        losingRun: { team: TEAMS, season: 2023, games: 8 },
        firstSeason: 2021,
        lastSeason: 2026,
        myTeam: 4,
        teamNames: names,
    };
}

/** The record book: three of each record, one fallen this season, and each team's best. */
export function records(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const game = (team, value, season, week) => ({
        team,
        season,
        week,
        value,
        other: (team % TEAMS) + 1,
        points: value > 20 ? value : 140.2,
        otherPoints: value > 90 ? 101.36 : value > 20 ? value + 58.4 : 140.2 - value,
    });
    const entry = (key, values, brokenThisSeason = false) => ({
        key,
        top: values.map((value, i) => game(i + 1, value, 2024 + (i % 3), 3 + i * 4)),
        yours: game(4, values[2] + 1, 2025, 9),
        brokenThisSeason,
    });
    const season = (key, values) => ({
        key,
        top: values.map((value, i) => ({
            team: i + 2,
            season: 2025 - i,
            week: null,
            value,
            other: null,
            points: null,
            otherPoints: null,
        })),
        yours: {
            team: 4,
            season: 2024,
            week: null,
            value: 1502.4,
            other: null,
            points: null,
            otherPoints: null,
        },
        brokenThisSeason: false,
    });
    return {
        records: [
            entry("most_week", [211.86, 204.1, 198.54]),
            entry("fewest_week", [41.2, 48.66, 50.02]),
            entry("biggest_win", [112.4, 101.2, 96.18], true),
            entry("closest_win", [0.02, 0.14, 0.2]),
            season("most_season", [1988.72, 1910.5, 1876.04]),
            season("best_start", [9, 7, 6]),
        ],
        teamBests: Array.from({ length: TEAMS }, (_, i) =>
            game(i + 1, 205 - i * 4.3, 2024 + (i % 3), 2 + i),
        ),
        firstSeason: 2024,
        lastSeason: 2026,
        otherRules: [2024],
        myTeam: 4,
        teamNames: names,
        seasonNames: { 2024: { 1: extremes ? "Q".repeat(80) : "Old Mud Hens" } },
    };
}

/** The league's waiver results: one run with bids, a lost claim of yours and the money. */
export function claimsNight(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const player = (k) => {
        const [name, position] = PLAYERS[k % PLAYERS.length];
        return { playerId: `c${k}`, name: extremes ? "N".repeat(60) : name, position, team: "KC" };
    };
    const lost = (team, bid, reason = "outbid", note = null) => ({ team, bid, reason, note });
    const claimed = (k, winner, bid, others, wouldHaveWon = null) => ({
        player: player(k),
        winner,
        bid,
        dropped: winner === null ? null : player(k + 9),
        others,
        wouldHaveWon,
    });
    return {
        week: 7,
        currentWeek: 8,
        bids: true,
        myTeam: 4,
        teamNames: names,
        runs: [
            {
                ranAt: "2026-10-21T08:00:00Z",
                players: [
                    claimed(1, 2, 41, [lost(4, 27), lost(7, 12)], 42),
                    claimed(2, 4, 9, [lost(5, 9, "order")]),
                    claimed(3, null, null, [
                        lost(8, 3, "other", "Unfortunately, your roster is full."),
                    ]),
                ],
                money: Array.from({ length: TEAMS }, (_, i) => ({
                    team: i + 1,
                    left: 100 - i * 6,
                })),
            },
        ],
    };
}

/** Prizes: a saved setup, a few decided and a few open. */
export function prizes(extremes = false) {
    const teamNames = rivalries(extremes).teamNames;
    const teams = Array.from({ length: 12 }, (_, i) => i + 1);
    const row = (kind, amount, winners, more = {}) => ({ kind, amount, winners, ...more });
    return {
        setup: {
            fee: 50,
            currency: "$",
            paid: teams.slice(0, 9),
            prizes: [
                { kind: "champion", amount: 300 },
                { kind: "most_points", amount: 100 },
                { kind: "weekly", amount: 10 },
            ],
            playoffWeeks: false,
            finish: {},
        },
        teams,
        teamNames,
        rows: [
            row("champion", 300, [], { open: true }),
            row("most_points", 100, [2], { open: true, value: 1010.4, margin: 31 }),
            ...Array.from({ length: 7 }, (_, w) =>
                row("weekly", 10, w === 2 ? [1, 4] : [w + 1], { week: w + 1, value: 140 + w }),
            ),
        ],
        totals: [
            { team: 1, won: 15 },
            { team: 2, won: 10 },
        ],
        offered: 540,
        paidIn: 450,
        expectedIn: 600,
        finishKnown: false,
    };
}

/** How teams were built: every team's points by source, your weeks and players. */
export function built(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const view = (i, skill) => {
        const points = { drafted: 700 - i * 20, added: 250 + i * 15, traded: 40 + i * 9 };
        if (skill) points.added -= 60;
        const player = (k, total) => {
            const [name, position] = PLAYERS[k % PLAYERS.length];
            const shown = extremes ? "N".repeat(60) : name;
            return { playerId: `b${k}`, name: shown, position, team: "KC", points: total };
        };
        return {
            points,
            best: {
                drafted: [player(1, 210.4), player(2, 160), player(3, 98.2)],
                added: [player(4, 88.1), player(5, 61)],
                traded: [player(6, 40.5)],
            },
            byWeek: Array.from({ length: 7 }, (_, w) => ({
                week: w + 1,
                points: { drafted: 110 - w * 8, added: 15 + w * 6, traded: w > 3 ? 12 : 0 },
            })),
        };
    };
    return {
        teams: Array.from({ length: TEAMS }, (_, i) => ({
            team: i + 1,
            all: view(i, false),
            skill: view(i, true),
        })),
        weeks: [1, 2, 3, 4, 5, 6, 7],
        missingWeeks: [],
        myTeam: 4,
        teamNames: names,
    };
}

/** The awards shelf: every team with a few, one with many weeks of one. */
export function awardShelves(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const kinds = [
        "high_score",
        "top_starter",
        "luckiest_win",
        "low_score",
        "left_on_bench",
        "toughest_loss",
    ];
    const teams = Array.from({ length: TEAMS }, (_, i) => {
        const badges = kinds
            .slice(0, 1 + (i % kinds.length))
            .map((kind, k) => ({ kind, weeks: [k + 1, k + 5, k + 9] }));
        return {
            team: i + 1,
            name: names[i + 1],
            total: badges.length * 3,
            badges,
        };
    });
    return {
        season: 2026,
        finishedWeeks: Array.from({ length: 11 }, (_, i) => i + 1),
        missingWeeks: [],
        teams,
        leaders: [{ kind: "toughest_loss", teams: [6], count: 3 }],
        mine: 4,
    };
}

/** Every team's players for the trade analyzer, and one trade's analysis. */
export function tradeLeague() {
    const p = (team, k) => {
        const [name, position] = PLAYERS[(team * 3 + k) % PLAYERS.length];
        return {
            playerId: `${team}-${k}`,
            name,
            position,
            team: k === 4 ? null : "KC",
            injury: k === 5 ? "IR" : null,
            rosPoints: tenth(140 - k * 12),
        };
    };
    return {
        week: 10,
        weeksCounted: 7,
        projectionsAt: "2026-12-15T12:00:00Z",
        maxPlayers: 10,
        deadlineWeek: 10,
        teams: NAMES.map((label, i) => ({
            teamId: String(i + 1),
            label,
            tendency: [null, "More likely to trade", "Less likely to trade"][i % 3],
            mine: i === 2,
            record: `${7 - (i % 7)}-${2 + (i % 7)}`,
            reserve: [`${i + 1}-5`],
            players: Array.from({ length: 12 }, (_, k) => p(i + 1, k)),
        })),
    };
}
export function tradeIdeas(extremes = false) {
    const league = tradeLeague();
    const mine = league.teams.find((t) => t.mine);
    const others = league.teams.filter((t) => !t.mine);
    const gives = [mine.players[1], ...(extremes ? [mine.players[2]] : [])];
    return {
        week: 10,
        weeksCounted: 7,
        hidden: false,
        unavailable: null,
        projectionsAt: "2026-12-15T12:00:00Z",
        offers: { available: false, offers: [] },
        ideas: others.slice(0, 3).map((team, i) => ({
            teamId: team.teamId,
            label: team.label,
            gives,
            gets: [team.players[i]],
            drops: extremes ? [team.players[i + 1]] : [],
            yourWeekly: extremes ? 123.4 : 3.2 - i,
            theirWeekly: -1.4,
            tendency: team.tendency,
        })),
    };
}
/** Offers for one named player (the first on the first other team): all with his team. */
export function tradeIdeasNamed(extremes = false) {
    const league = tradeLeague();
    const mine = league.teams.find((t) => t.mine);
    const team = league.teams.find((t) => !t.mine);
    const found = tradeIdeas(extremes);
    return {
        ...found,
        ideas: [1, 2, 3].map((k) => ({
            teamId: team.teamId,
            label: team.label,
            gives: [mine.players[k]],
            gets: [team.players[0]],
            drops: [],
            yourWeekly: 2.4 - k * 0.5,
            theirWeekly: -0.9 - k * 0.3,
            tendency: team.tendency,
        })),
    };
}
/** The ideas page of an account that keeps offers: one offered, one turned down. */
export function tradeIdeasWithOffers(extremes = false) {
    const found = tradeIdeas(extremes);
    const [first, second] = found.ideas;
    const offer = (idea, status, n) => ({
        id: String(n).repeat(64),
        teamId: idea.teamId,
        label: idea.label,
        gives: idea.gives,
        gets: idea.gets,
        week: found.week,
        yourWeekly: idea.yourWeekly,
        theirWeekly: idea.theirWeekly,
        status,
        at: "2026-12-20T12:00:00Z",
    });
    return {
        ...found,
        ideas: found.ideas.slice(2),
        offers: {
            available: true,
            offers: [offer(first, "offered", 1), offer(second, "refused", 2)],
        },
    };
}
export function tradeAnalysis(extremes = false) {
    const league = tradeLeague();
    // The person's own team first, as the analyzer opens (they are "You" in the answer).
    const a = league.teams.find((t) => t.mine);
    const b = league.teams.find((t) => !t.mine);
    const side = (team, gives, gets, delta) => ({
        teamId: team.teamId,
        label: team.label,
        gives,
        gets,
        dropped: delta > 0 ? [team.players[11]] : [],
        pointsGiven: tenth(gives.reduce((n, x) => n + x.rosPoints, 0)),
        pointsGot: tenth(gets.reduce((n, x) => n + x.rosPoints, 0)),
        pointsDelta: delta,
        lineupBefore: 1400,
        lineupAfter: tenth(1400 + delta),
        lineupDelta: delta,
        value: delta,
        starts: gets
            .map((p) => ({ player: p, before: 0, after: 0.86 }))
            .concat(gives.map((p) => ({ player: p, before: 0.93, after: 0 }))),
        weekly: Array.from({ length: 7 }, (_, k) => ({
            week: 10 + k,
            change: tenth((delta / 7) * (1 + (k % 3 === 1 ? -1.6 : 0.3 * (k % 3)))),
            bye: k === 3 ? [gets[0].name] : [],
        })),
    });
    const big = extremes ? 1234.5 : 30;
    return {
        week: 10,
        weeksCounted: 7,
        projectionsAt: "2026-12-15T12:00:00Z",
        byesKnown: true,
        confidence: { favoured: b.teamId, gap: big * 2.5, rate: 0.65 },
        sides: [
            side(a, [a.players[0]], [b.players[0], b.players[1]], -big),
            side(b, [b.players[0], b.players[1]], [a.players[0]], big),
        ],
    };
}

/** Both lineups of the week, from the same made-up team as `lineupAdvice`. */
/** A game that is on, and what just happened in it (#2007): the two answers. */
export function justNow() {
    const both = bothLineups(true);
    const [mine, theirs] = [both.seats[0].mine, both.seats[0].theirs];
    const line = (n, player, side, words, points) => ({
        at: `2026-12-20T18:0${n}:00Z`,
        playerId: player.playerId,
        side,
        words,
        points,
    });
    return {
        lineup: {
            ...lineupAdvice(),
            live: {
                points: 61.4,
                opponentPoints: 58.4,
                left: 3,
                opponentLeft: 4,
                rough: true,
                unscored: false,
                ended: false,
                known: true,
                asOf: null,
            },
        },
        both: {
            ...both,
            momentsSince: "2026-12-20T18:00:00Z",
            moments: [
                line(4, mine, "mine", "34-yard touchdown catch", 10.4),
                line(3, theirs, "theirs", "Taken back: touchdown pass", -5.2),
                line(2, mine, "mine", "2 catches, 31 yards", 5.1),
                line(1, theirs, "theirs", "Field goal from 48", 4),
            ],
        },
    };
}

/** The rest of the week's games, to step through from Both lineups (#2005). */
export function otherGames() {
    const side = (teamId, name, points, left) => ({
        teamId,
        name,
        points,
        left,
        projected: points + 40,
        chance: 0.5,
    });
    const long = "The Featherstonehaugh-Worthington Invitational";
    return {
        teamId: "1",
        around: {
            games: [
                { first: side("1", "Your team", 61.4, 3), second: side("2", "Rivals", 55, 4) },
                { first: side("3", long, 88.2, 2), second: side("4", "Gridiron Gurus", 71.9, 5) },
            ],
            ranked: [],
            idle: [],
            asOf: "2026-12-20T17:00:00Z",
            before: false,
        },
    };
}

export function bothLineups(extremes = false) {
    const { best } = lineupAdvice(extremes);
    const other = (player, i) => ({
        ...player,
        playerId: `Rival ${i}`,
        name: player.name.replace("Player", "Rival"),
        projected: 9 + i,
        injury: i % 2 === 1 ? "Questionable" : player.injury,
        kickoff: "2026-12-20T18:00:00Z",
        meets: { opponent: "PHI", home: true },
    });
    const men = best.flatMap(({ player }) => (player === null ? [] : [player]));
    const side = (name, teamId, bench) => ({
        name,
        teamId,
        shown: "set",
        projected: 96.4,
        scored: extremes ? 61.4 : null,
        bench,
    });
    return {
        week: 9,
        current: true,
        mine: side("Your team", "1", men.slice(0, 5)),
        theirs: side("Gridiron Gurus", "2", men.slice(0, 3).map(other)),
        seats: best.map(({ slot, player }, i) => ({
            slot,
            mine: player,
            theirs: other(player ?? men[0], i),
        })),
    };
}

/** The Lineup tab: a hole, a change, an upside swap and close calls (made-up players).
 * `extremes`: very long names, certain odds, and nothing to change. */
/** Weeks ahead: a tight end on a bye in week 10, a kicker spot open in week 11. */
export function weeksAhead(extremes = false) {
    const player = (name, position) => ({
        playerId: name,
        name: extremes ? `${name} Featherstonehaugh-Worthington III` : name,
        position,
        team: "KC",
        injury: null,
    });
    const roster = [
        ["QB", player("Quinn Alpha", "QB"), 18.4],
        ["RB", player("Rex One", "RB"), 13.1],
        ["WR", player("Walt One", "WR"), 12.2],
        ["TE", player("Tom End", "TE"), 8.6],
        ["FLEX", player("Rex Two", "RB"), 9.9],
        ["K", player("Ken Kicks", "K"), 7.5],
    ];
    const bye = {
        10: [player("Tom End", "TE"), player("Rex Two", "RB"), player("Sam Wide", "WR")],
    };
    const gone = { 10: "TE", 11: "K" };
    const week = (n) => {
        const lineup = roster
            .filter(([slot]) => slot !== gone[n])
            .map(([slot, who, points]) => ({ slot, player: who, points }));
        const points = Math.round(lineup.reduce((sum, seat) => sum + seat.points, 0) * 10) / 10;
        const open = gone[n] === undefined ? [] : [gone[n]];
        return { week: n, points, byes: bye[n] ?? [], open, lineup };
    };
    return {
        week: 9,
        weeks: [10, 11, 12, 13, 14, 15, 16, 17].map(week),
        byesKnown: true,
        out: null,
        projectionsAt: "2026-11-08T12:00:00Z",
    };
}

export function lineupAdvice(extremes = false, guillotine = false, fine = false) {
    const player = (name, position, projected, injury = null) => ({
        playerId: name,
        name: extremes ? `${name} Featherstonehaugh-Worthington III` : name,
        position,
        team: "KC",
        injury,
        projected,
        meets: { opponent: "DAL", home: false },
        low: Math.round(projected * 3) / 10,
        high: Math.round(projected * 18) / 10,
    });
    const swap = (start, sit, pointsChange, oddsChange) => ({
        start,
        sit,
        pointsChange,
        oddsChange,
        moves: [],
    });
    const side = (id, name, points, left) => ({ teamId: String(id), name, points, left });
    const advice = {
        around: {
            games: [
                {
                    first: side(1, "Your team", 41.2, 5),
                    second: side(2, "Gridiron Gurus", 38.9, 4),
                },
                {
                    first: side(3, "The Extraordinarily Long Team Name Of The Century", 101.35, 0),
                    second: side(4, "Team 4", 77, 0),
                },
            ],
            ranked: [side(5, "Hail Marys", 88.4, 1), side(6, "Bench Warmers", null, null)],
            idle: ["Endzone Elders"],
            asOf: "2026-11-08T19:00:00Z",
        },
        week: 9,
        bench: [
            player("Spare Receiver", "WR", 8.4),
            player("Spare Back", "RB", 6.1, "Questionable"),
            { ...player("Idle Passer", "QB", 0), meets: undefined },
        ],
        reserve: [player("Hurt Kicker", "K", 0, "IR")],
        team: "Your team",
        opponent: extremes ? "The Extraordinarily Long Team Name Of The Century" : "Gridiron Gurus",
        teamId: "1",
        opponentId: "2",
        noOdds: null,
        notes: [],
        startersKnown: true,
        fine: false,
        oddsSet: extremes ? 0.001 : 0.31,
        oddsBest: extremes ? 0.999 : 0.42,
        oddsIfTheyFix: 0.4,
        pointsSet: 96.4,
        pointsBest: 110.2,
        opponentPoints: 118.6,
        holes: [
            {
                slot: "RB",
                player: player("Devon Pryce", "RB", 0, "Out"),
                reason: "Out",
                fix: swap(player("Jamal Frost", "RB", 9.8), null, 9.8, 0.08),
            },
            { slot: "DEF", player: null, reason: "empty", fix: null },
        ],
        changes: [
            swap(player("Aiden Cross", "WR", 13.1), player("Colt Reyes", "WR", 9.1), 4, 0.03),
        ],
        upside: {
            kind: "more upside",
            swap: swap(
                player("Silas Boone", "QB", 17.9),
                player("Eli Marsh", "TE", 18),
                -0.1,
                0.007,
            ),
        },
        closeCalls: [
            swap(player("Nate Okafor", "WR", 8.4), player("Tyrell Hobbs", "WR", 9), -0.6, -0.005),
        ],
        best: ["QB", "RB", "RB", "WR", "WR", "TE", "SUPER_FLEX", "K", "DEF"].map((slot, i) => ({
            slot,
            player: slot === "DEF" ? null : player(`Player ${i + 1}`, "WR", 18 - i),
        })),
        projectionsAt: "2026-12-15T12:00:00Z",
        // A Questionable starter and the bench player to name for him (Sleeper auto-subs).
        autoSubs: [
            {
                starter: player("Marcus Vane", "WR", 12.4, "Questionable"),
                sub: player("Reid Calloway", "WR", 8.2),
                before: "2026-12-20T18:00:00Z",
            },
        ],
    };
    // Games under way: the score so far, and a starter who is locked.
    if (extremes) {
        advice.live = {
            points: 61.4,
            opponentPoints: 85.4,
            left: 3,
            opponentLeft: 2,
            rough: true,
            unscored: false,
            ended: false,
            known: true,
            asOf: null,
        };
        advice.best[0].player = { ...advice.best[0].player, locked: true, scored: 24.3 };
    }
    // A playoff week, with the longest words it can have in the card's title.
    if (!guillotine)
        advice.playoffs = extremes
            ? { round: "quarterfinals", state: "bye", lastWeek: false }
            : { round: "semifinals", state: "in", lastWeek: false };
    // Nothing worth changing: the one small swap sits with the close calls.
    if (fine)
        return {
            ...advice,
            fine: true,
            oddsBest: 0.314,
            oddsIfTheyFix: null,
            pointsBest: 97,
            holes: [],
            autoSubs: extremes ? advice.autoSubs : [],
            changes: [],
            upside: null,
            closeCalls: [
                swap(player("Aiden Cross", "WR", 9.7), player("Colt Reyes", "WR", 9.1), 0.6, 0.004),
                ...advice.closeCalls,
            ],
        };
    if (!guillotine) return advice;
    const names = ["Gridiron Gurus", "Fourth and Long", "Your team", "Waiver Wire Wizards"];
    return {
        ...advice,
        opponent: null,
        opponentPoints: null,
        oddsSet: null,
        oddsBest: null,
        oddsIfTheyFix: null,
        survive: {
            teamsLeft: names.length,
            chanceSet: extremes ? 0.001 : 0.82,
            chanceBest: extremes ? 0.999 : 0.93,
            chanceIfTheyFix: 0.91,
            teams: names.map((name, i) => ({
                team: extremes ? `The Extraordinarily Long Team Name Number ${i}` : name,
                chanceOut: [0.41, 0.29, 0.18, 0.12][i],
                mine: i === 2,
                teamId: String(i + 1),
                points: extremes ? 100.5 + i : 61.2 + 4 * i,
                projected: 96.4 + 5 * i,
                left: i,
            })),
            lastWeek: false,
        },
    };
}

/** The teams of a guillotine league in week 9: four still in, the rest out one a week.
 * `out`: yours went last week. */
export function guillotineLeague(extremes = false, out = false) {
    const long = (name, i) => (extremes ? `The Extraordinarily Long Team Name Number ${i}` : name);
    const names = ["Gridiron Gurus", "Fourth and Long", "Your team", "Waiver Wire Wizards"];
    const teams = names
        .map((name, i) => ({
            teamId: i + 1,
            name: long(name, i),
            mine: i === 2,
            budgetLeft: 40 + 20 * i,
            waiverRank: null,
        }))
        .filter((team) => !(out && team.mine));
    const gone = Array.from({ length: 8 }, (_, i) => ({
        teamId: i + 5,
        name: long(`Team ${i + 5}`, i + 5),
        mine: false,
        week: 8 - i,
    }));
    if (out) gone.unshift({ teamId: 3, name: long("Your team", 3), mine: true, week: 8 });
    return {
        finalWeek: 12,
        out: gone,
        outWeek: out ? 8 : null,
        over: false,
        teams,
        teamsOut: gone.length,
        usesFaab: true,
        weeksLeft: 4,
        youAreOut: out,
    };
}

/** A finished week's story, made by the backend from a made-up 12-team league (the facts,
 * the built-in sentences, both copies); `extremes` has a 90-character name without a space
 * and an emoji one. */
export function weekStory(extremes = false) {
    const all = JSON.parse(readFileSync(new URL("./story-fixture.json", import.meta.url), "utf8"));
    return { ...(extremes ? all.extremes : all.normal), mine: 4 };
}

/** A board with only what the page before a draft shows: who usually goes when. */
export function usualPicks() {
    const names = ["Amon-Ra St. Brown", "Marquez Valdes-Scantling", "Bijan Robinson"];
    const players = Array.from({ length: 24 }, (_, i) => ({
        playerId: String(5000 + i),
        name: names[i % 3],
        position: ["WR", "WR", "RB"][i % 3],
        team: ["DET", "KC", "ATL"][i % 3],
        adp: i + 1.4,
        value: 100 - i,
        points: 300 - i,
        valueRank: i + 1,
        overallTier: 1,
        positionTier: 1,
        adpGap: 0,
        adpChange: null,
        label: null,
        injury: null,
        bye: null,
    }));
    return {
        adpDays: 8,
        historyDays: 3,
        players,
        replacement: {},
        season: "2027",
        teams: 12,
        ppr: 1,
    };
}

/** One player as his view shows him: a bye, a missed week and two weeks ahead. */
export function playerView() {
    const player = {
        playerId: "1",
        name: PLAYERS[0][0],
        position: PLAYERS[0][1],
        team: "KC",
        injury: "Questionable",
        updatedAt: null,
        perGame: 14.2,
        projected: 13.8,
        counted: null,
        averaged: false,
        statusChanged: false,
    };
    const points = [
        18.4,
        7.2,
        null,
        22.9,
        15.1,
        null,
        11.6,
        30.3,
        9.8,
        16.4,
        12.2,
        19.9,
        0,
        21,
        14,
    ];
    return {
        playerId: "1",
        status: "yours",
        owner: "Your Team",
        closed: null,
        bodyPart: "Ankle",
        byeWeek: 6,
        restPoints: 14.1,
        restWeeks: 1,
        matchup: {
            opponent: "DEN",
            home: true,
            kickoff: "2026-12-25T21:30:00Z",
            started: false,
            over: false,
            scored: null,
            scoredAt: null,
        },
        // What he did in each game, as the server words it: on one line.
        games: points.map((p, i) => ({
            week: i + 1,
            points: p,
            bye: i === 5,
            ...(p === null
                ? {}
                : {
                      line: `${12 + (i % 9)} car, ${Math.round(p * 4)} yds${p > 15 ? ", 1 TD" : ""} \u00b7 ${1 + (i % 4)} rec (${3 + (i % 4)} tgt), ${Math.round(p * 1.5)} yds \u00b7 ${58 + i}% snaps`,
                  }),
        })),
        // A back who has had more of the work in his last games.
        usage: points.flatMap((p, i) =>
            p === null
                ? []
                : [
                      {
                          week: i + 1,
                          snaps: (i > 11 ? 74 : 50) + (i % 4),
                          targets: 3 + (i % 4),
                          carries: 12 + (i % 9),
                          nearGoal: i % 4,
                      },
                  ],
        ),
        season: { games: 13, points: 198.8, perGame: 15.3, rank: 11, ranked: 92 },
        // What is new about him: all three facts, the longest the line gets.
        latest: {
            newsAt: new Date(Date.now() - 3 * 3_600_000).toISOString(),
            adds: 112400,
            depth: "2nd WR (right)",
        },
        opponents: Object.fromEntries(
            "LAC @PHI @NYG BAL @JAX . LV DET @BUF WAS @DEN IND @DAL @HOU LAR DEN @LV"
                .split(" ")
                .map((team, i) => [i + 1, team[0] === "@" ? `@ ${team.slice(1)}` : `vs ${team}`])
                .filter(([week]) => week !== 6),
        ),
        ahead: {
            week: 16,
            player,
            status: "yours",
            inReserve: false,
            owner: "Your Team",
            addable: null,
            weeks: [
                { week: 16, points: 13.8 },
                { week: 17, points: 14.1 },
            ],
            thisWeekSource: "Sleeper's projection for this week",
            laterWeeksSource: "Sleeper's season projection per game",
            notes: [],
            projectionsAt: null,
        },
    };
}

/** Another player, on another team, to put beside him: fewer games, a better finish. */
export function otherPlayer() {
    const view = playerView();
    const points = [
        9.1,
        12.4,
        6.8,
        null,
        14.2,
        17.7,
        8.3,
        null,
        21.5,
        13,
        18.8,
        24.6,
        11.9,
        16.2,
        22.4,
    ];
    return {
        ...view,
        playerId: "4",
        status: "taken",
        owner: "Gridiron Gang",
        bodyPart: null,
        byeWeek: 8,
        restPoints: 16.9,
        latest: null,
        games: points.map((p, i) => ({ week: i + 1, points: p, bye: i === 7 })),
        season: { games: 13, points: 196.9, perGame: 15.1, rank: 12, ranked: 92 },
        ahead: {
            ...view.ahead,
            status: "taken",
            owner: "Gridiron Gang",
            player: {
                ...view.ahead.player,
                playerId: "4",
                name: PLAYERS[3][0],
                position: PLAYERS[3][1],
                team: "DET",
                injury: null,
                projected: 15.6,
            },
            weeks: [
                { week: 16, points: 15.6 },
                { week: 17, points: 16.9 },
            ],
        },
    };
}

/** The same player when nobody has him, and what adding him is worth (`/swap`). */
export function freePlayer() {
    const view = playerView();
    const { player } = view.ahead;
    return {
        view: {
            ...view,
            status: "free",
            owner: null,
            ahead: { ...view.ahead, status: "free", owner: null, addable: "claim" },
        },
        swap: {
            week: 16,
            weeks: 2,
            basis: "helper",
            allowed: true,
            reasons: [],
            notes: [],
            add: player,
            drop: { ...player, playerId: "2", name: PLAYERS[1][0], injury: null },
            dropChosen: true,
            free: true,
            owner: null,
            addable: "claim",
            gain: 1.2,
            gainThisWeek: 0.4,
            floor: 6,
            clearsFloor: false,
            bestDrop: null,
            bestDropGain: null,
            toIr: null,
            overLimit: null,
            thisWeekSource: "Sleeper's projection for this week",
            laterWeeksSource: "Sleeper's season projection per game",
            projectionsAt: null,
        },
    };
}

/** Has this commit's server answer for the made-up ESPN league, now, so no answers are kept
 * in the repository: two pull requests can't collide on them, and they are never older than
 * the server (a committed copy broke main on 27 December). Needs `uv` and `backend/`. */
function madeByTheServer() {
    const folder = mkdtempSync(join(tmpdir(), "espn-league-"));
    const file = join(folder, "answers.json");
    // None of the settings a shell may hold for a real server.
    const env = Object.fromEntries(
        Object.entries(process.env).filter(([name]) => !name.startsWith("ONTHECLOCK_")),
    );
    try {
        const made = spawnSync(
            "uv",
            ["run", "--locked", "python", "-m", "tests.espn_e2e_league", file],
            {
                cwd: fileURLToPath(new URL("../../../backend/", import.meta.url)),
                env,
                encoding: "utf8",
                timeout: 150_000,
            },
        );
        if (made.status !== 0)
            throw new Error(
                `the server could not answer for the made-up ESPN league: ${made.error?.message ?? made.stderr}`,
            );
        return JSON.parse(readFileSync(file, "utf8"));
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
}

/** The made-up ESPN league beside the Sleeper one above (issue #1927): what the real server
 * answers for it, written by backend/tests/espn_e2e_league.py. Twelve teams numbered 1 to 13
 * without 7, in week 11 with games on. `answer` takes a request's path and query, without the
 * origin; `null` is a question this league has no answer for, which the check counts as a
 * fault. */
export function espnLeague() {
    const { answers, nfl, leagues, practiceLeagues, ...league } = madeByTheServer();
    // A second league beside it, with the same answers: "Your players" needs two.
    const second = { ...leagues[0], leagueId: `${league.leagueId}2`, name: "Second League" };
    const ids = [league.leagueId, second.leagueId];
    const answer = (path) => {
        if (path === "/api/v1/espn/leagues") return [...leagues, second];
        if (path === "/api/v1/practice/espn-leagues") return practiceLeagues;
        // Pages with no league in their address: touchdown luck, playing time, past drafts.
        const whole = nfl[decodeURIComponent(path.slice("/api/v1/".length))];
        if (whole !== undefined) return whole;
        const under = ids
            .map((id) => `/api/v1/espn/leagues/${id}/`)
            .find((start) => path.startsWith(start));
        if (under === undefined) return null;
        const asked = decodeURIComponent(path.slice(under.length));
        return answers[asked] ?? answers[asked.split("?")[0]] ?? null;
    };
    // The name the player's view's "Compare with another player" is given.
    const compared = Object.keys(answers)
        .find((key) => key.startsWith("player?name="))
        .slice("player?name=".length);
    return { ...league, compared, answer };
}

/** All players (issue #2008): fifty to a page, two pages. The second name is long, and some
 * rows have no numbers or no club. */
export function playerList(page = 1) {
    const holders = ["yours", "free", "taken"];
    const players = Array.from({ length: 50 }, (_, i) => {
        const at = (page - 1) * 50 + i;
        const status = holders[at % 3];
        return {
            playerId: `list${at}`,
            name: at === 1 ? "Marquez Valdes-Scantling" : `Player Number ${at}`,
            position: ["QB", "RB", "WR", "TE", "K", "DEF"][at % 6],
            team: at === 4 ? null : "KC",
            ...(at === 4 ? {} : { meets: { opponent: "DAL", home: at % 2 === 0 } }),
            status,
            owner: status === "taken" ? "The Longest Team Name In The League" : null,
            addable: status === "free" ? "claim" : null,
            injury: at === 2 ? "Questionable" : null,
            points: at === 5 ? null : 188.4 - at,
            perGame: at === 5 ? null : 15.7,
            games: 4,
            expected: at === 5 ? null : 14.2,
            bye: at === 4 ? null : 9,
            ...(at === 5 ? {} : { last: 21.4, owned: 100 - (at % 90), started: 62, change: -12 }),
            // Big figures, as a whole season has, so a narrow phone is tried with them.
            use:
                at % 6 >= 4
                    ? null
                    : {
                          snaps: 100,
                          touches: 388,
                          targets: 188,
                          carries: 345,
                          nearGoal: 62,
                          catches: 128,
                          yards: at === 5 ? null : 1888,
                          touchdowns: 18,
                          passes: 612,
                          passYards: 4888,
                          passTouchdowns: 44,
                          interceptions: 12,
                      },
        };
    });
    return {
        firstWeek: 13,
        week: 16,
        weeks: 16,
        scored: true,
        hidden: 2,
        total: 100,
        page,
        more: page < 2,
        players,
    };
}

/** Dynasty values with 30 days behind them: who rose, who fell, and one who is new. */
export function dynastyMovers() {
    return {
        format: "1qb",
        season: "2027",
        horizon: 3,
        teams: 12,
        fittedOn: "ppr startups 2021-2024",
        players: Array.from({ length: 24 }, (_, i) => ({
            playerId: `p${i}`,
            name: i === 1 ? "Marquez Valdes-Scantling" : `Player Number ${i}`,
            position: ["QB", "RB", "WR", "TE"][i % 4],
            team: "KC",
            place: i + 1,
            value: 300 - i * 10,
            ...(i === 3
                ? { change: { places: null, value: null, new: true } }
                : { change: { places: (i % 2 ? -1 : 1) * (i + 3), value: i % 2 ? -8 : 8 } }),
        })),
        changeDays: 30,
        countingSince: "2026-12-28",
        picks: [{ round: 1, slot: null, value: 100 }],
        margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
        evenLead: 0.1,
    };
}

/** One dynasty player's value over the days kept. */
export function valueLine() {
    return {
        playerId: "p0",
        format: "1qb",
        points: [
            { day: "2026-12-28", value: 250, place: 4 },
            { day: "2027-01-12", value: 270, place: 2 },
            { day: "2027-01-27", value: 294, place: 1 },
        ],
    };
}

/** The week's matchup in words, before it is played (made-up clubs). */
export function weekPreview() {
    return {
        week: 9,
        state: "preview",
        me: "Ferret Legion",
        them: "The Extraordinarily Long Named Crab Syndicate",
        headline:
            "Ferret Legion are favored by 6 over The Extraordinarily Long Named Crab Syndicate",
        sentences: [
            "Ferret Legion have a 66% chance to win.",
            "You have won 3 of your 5 games with them.",
            "Ferret Legion's quarterback is expected to score 4 more.",
            "Player One leads Ferret Legion at 21.4 expected points.",
            "Ferret Legion are at 62% to make the playoffs.",
        ],
        chance: 0.66,
        positions: [
            { position: "QB", mine: 21.4, theirs: 17.2 },
            { position: "RB", mine: 24.1, theirs: 28.9 },
            { position: "WR", mine: 31.8, theirs: 27.5 },
            { position: "TE", mine: 8.2, theirs: 11.4 },
            { position: "K", mine: 8.5, theirs: 8.1 },
            { position: "DEF", mine: 7.0, theirs: 6.2 },
        ],
        others: ["Night Newts are favored by 2 over Quiet Otters."],
        first: { away: "KC", home: "BUF", kickoff: "2026-11-06T01:15:00Z" },
        last: { away: "DAL", home: "NYG", kickoff: "2026-11-10T01:15:00Z" },
        madeAt: "2026-11-05T18:00:00Z",
        started: false,
        late: false,
        swapOpen: true,
    };
}

/** Season preview: twelve teams after their draft, yours opened. */
export function seasonPreview(extremes = false) {
    const names = rivalries(extremes).teamNames;
    const spots = ["QB", "RB1", "RB2", "WR1", "WR2", "TE", "FLEX", "K", "DEF"];
    const players = [
        "Josh Allen",
        "Bijan Robinson",
        "Jahmyr Gibbs",
        extremes ? "Amon-Ra St. Brown-Featherstonehaugh" : "Ja'Marr Chase",
        "Puka Nacua",
        "Trey McBride",
        "Saquon Barkley",
        "Brandon Aubrey",
        "Denver Broncos",
    ];
    const clubs = ["BUF", "ATL", "DET", "CIN", "LAR", "ARI", "PHI", "DAL", "DEN"];
    return {
        season: "2027",
        frozen: false,
        madeAt: "2027-09-01T12:00:00Z",
        regularWeeks: 14,
        playoffTeams: 6,
        leagueSettings: true,
        myTeam: 1,
        teams: Array.from({ length: 12 }, (_, i) => ({
            team: i + 1,
            name: names[i + 1] ?? `Team ${i + 1}`,
            playoffs: [0.81, 0.999, 0.74, 0.66, 0.58, 0.55, 0.47, 0.41, 0.33, 0.24, 0.18, 0.004][i],
            bye: 0.17,
            title: [0.14, 0.27, 0.11, 0.1, 0.08, 0.08, 0.07, 0.05, 0.04, 0.03, 0.02, 0.01][i],
            finishBest: 1 + Math.floor(i / 2),
            finishWorst: Math.min(12, 6 + i),
            wins: (92 - i * 4) / 10,
            points: 1800 - i * 30,
            strongest: "WR1",
            weakest: "TE",
            opponent: i % 2 === 0 ? i + 2 : i,
            winsNow: 0,
            lossesNow: 0,
            tiesNow: 0,
            lineup: spots.map((label, n) => ({
                label,
                playerId: `sleeper:${label === "DEF" ? "DEN" : 4000 + n}`,
                playerName: players[n],
                position: label.replace(/\d|FLEX/g, "") || "RB",
                club: clubs[n],
                points: 300 - n * 20,
                leagueRank: 1 + ((n + i) % 12),
            })),
        })),
    };
}

/** Three finished drafts of a 12-team league, one with a team whose manager has left. */
export function pastDrafts(extremes = false) {
    const long = extremes ? "W".repeat(40) : "Office Champs";
    const names = Object.fromEntries(
        Array.from({ length: 11 }, (_, i) => [String(i + 1), `${long} ${i + 1}`]),
    );
    const picks = Array.from({ length: 12 * 6 }, (_, n) => {
        const round = Math.floor(n / 12) + 1;
        const place = n % 12;
        const over = ((n * 37) % 241) - 120;
        return {
            pickNo: n + 1,
            round,
            team: round % 2 === 1 ? place + 1 : 12 - place,
            playerId: String(4000 + n),
            name: extremes ? `Maximiliano Featherstonehaugh-${n}` : `Sam Player ${n + 1}`,
            position: ["RB", "WR", "QB", "TE"][n % 4],
            club: "KC",
            keeper: n === 5,
            amount: null,
            points: 150 + over,
            games: n % 17,
            rank: n % 17 === 0 ? null : (n % 40) + 1,
            over,
            unrated: false,
        };
    });
    const season = (year) => ({
        season: String(year),
        kind: "snake",
        teams: 12,
        teamNames: names,
        myTeam: 3,
        picks,
    });
    return { seasons: [2025, 2024, 2023].map(season), notes: [], closed: null };
}

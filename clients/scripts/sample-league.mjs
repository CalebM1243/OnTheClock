// Makes the sample league's answers (/app/sample/, issue #2533): one made-up league, with
// invented players, so every page tells one story. Run after changing it:
//   node --experimental-strip-types scripts/sample-league.mjs && npx prettier --write src/sample/league
// The files are typed against core/api.gen.ts, so an answer that changed shape fails tsc.
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

import { SAMPLE_STATE, sampleLeague } from "../src/dashboard/front/peek-sample.ts";
import { clubOf } from "../src/teams/clubs.ts";

const WEEK = SAMPLE_STATE.week;
const DONE = WEEK - 1;
const SEASON = Number(SAMPLE_STATE.season);
const MINE = 1;
const READ_AT = "2026-11-10T15:30:00Z";
const SUNDAY = "2026-11-15T18:00:00Z";
const REGULAR_WEEKS = 14;
const PLAYOFF_TEAMS = 6;

let seed = 20261110;
const random = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed / 2147483648;
};
const round = (x, places = 1) => Math.round(x * 10 ** places) / 10 ** places;
const between = (low, high) => low + random() * (high - low);
const sum = (list) => list.reduce((a, b) => a + b, 0);

const front = sampleLeague();
const TEAMS = front.managers.map((m, i) => ({ id: i + 1, name: m.teamName }));
const nameOf = (id) => TEAMS[id - 1].name;

/** Each week's score and opponent for each team, as the front page's card has them. */
const scoreOf = new Map();
const opponentOf = new Map();
for (const [week, entries] of front.weeks) {
    for (const entry of entries) {
        scoreOf.set(`${week}:${entry.rosterId}`, entry.points);
        const other = entries.find(
            (e) => e.matchupId === entry.matchupId && e.rosterId !== entry.rosterId,
        );
        opponentOf.set(`${week}:${entry.rosterId}`, other.rosterId);
    }
}
const score = (week, team) => scoreOf.get(`${week}:${team}`);
const opponent = (week, team) =>
    week <= WEEK ? opponentOf.get(`${week}:${team}`) : ((team + week) % 12) + 1;

// ---- Players ----
const FIRST = [
    "Ace",
    "Bram",
    "Cal",
    "Dov",
    "Ellis",
    "Ford",
    "Gus",
    "Hart",
    "Ivo",
    "Jett",
    "Kit",
    "Lior",
    "Mace",
    "Nico",
    "Oren",
    "Pax",
    "Quill",
    "Rafe",
    "Soren",
    "Teo",
    "Ulan",
    "Vance",
    "Wes",
    "Zane",
];
const LAST = [
    "Alder",
    "Brisco",
    "Corwin",
    "Dunmore",
    "Everly",
    "Fairbank",
    "Garrick",
    "Holloway",
    "Ivers",
    "Juneau",
    "Kestrel",
    "Langford",
    "Merriweather",
    "Norcross",
    "Ombry",
    "Penrose",
    "Quimby",
    "Ravenel",
    "Stroud",
    "Thackery",
    "Underhill",
    "Varga",
    "Whitlock",
    "Yardley",
];
const CLUBS = [
    "ARI",
    "ATL",
    "BAL",
    "BUF",
    "CAR",
    "CHI",
    "CIN",
    "CLE",
    "DAL",
    "DEN",
    "DET",
    "GB",
    "HOU",
    "IND",
    "JAX",
    "KC",
    "LAC",
    "LAR",
    "LV",
    "MIA",
    "MIN",
    "NE",
    "NO",
    "NYG",
    "NYJ",
    "PHI",
    "PIT",
    "SEA",
    "SF",
    "TB",
    "TEN",
    "WAS",
];
/** Who each club plays this week: neighbours in a shuffled list. */
const against = new Map();
CLUBS.forEach((club, i) => {
    const other = CLUBS[i % 2 === 0 ? i + 1 : i - 1];
    against.set(club, i % 2 === 0 ? `vs ${other}` : `@ ${other}`);
});
const BASE = { QB: [15, 23], RB: [7, 18], WR: [7, 17], TE: [5, 12], K: [6, 10], DEF: [5, 10] };
const taken = new Set();
let made = 0;
function player(position) {
    made += 1;
    const [low, high] = BASE[position];
    let name;
    do {
        name = `${FIRST[Math.floor(random() * FIRST.length)]} ${LAST[Math.floor(random() * LAST.length)]}`;
    } while (taken.has(name));
    taken.add(name);
    const club = CLUBS[made % CLUBS.length];
    return {
        id: `s${made}`,
        name: position === "DEF" ? `${clubOf(club).city} ${clubOf(club).name}` : name,
        position,
        team: club,
        perGame: round(between(low, high)),
        injury: null,
    };
}
const ROSTER = [
    "QB",
    "RB",
    "RB",
    "WR",
    "WR",
    "TE",
    "K",
    "DEF",
    "RB",
    "WR",
    "QB",
    "RB",
    "WR",
    "TE",
    "WR",
];
const SLOTS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"];
const rosters = new Map(TEAMS.map((t) => [t.id, ROSTER.map((p) => player(p))]));
const FREE = ["RB", "RB", "WR", "WR", "WR", "QB", "QB", "TE", "TE", "K", "K", "DEF", "DEF"].map(
    (p) => {
        const one = player(p);
        one.perGame = round(one.perGame * 0.62);
        return one;
    },
);
/** This week's expected points, the same on every page that shows them. */
const projection = new Map();
for (const list of [...rosters.values(), FREE])
    for (const p of list) projection.set(p.id, round(p.perGame * between(0.85, 1.15)));

const mine = rosters.get(MINE);
const hurt = mine[2];
hurt.injury = "Questionable";

/** One player of yours is out this week and two clubs that play each other are off, so a bye
 * and an injury both read right. The clubs hold no kicker, defense or starter of yours. */
const rostered = [...rosters.values()].flat();
const spareTight = mine
    .filter((p) => p.position === "TE")
    .sort((a, b) => projection.get(a.id) - projection.get(b.id))[0];
const busy = (club) =>
    rostered.some((p) => p.team === club && ["K", "DEF"].includes(p.position)) ||
    mine.some((p) => p.team === club && p.perGame >= 9);
const BYE = CLUBS.filter((c, i) => i % 2 === 0 && !busy(c) && !busy(CLUBS[i + 1]))
    .slice(0, 1)
    .flatMap((c) => [c, CLUBS[CLUBS.indexOf(c) + 1]]);
if (BYE.length === 0) throw new Error("no two clubs can be off; change the seed");
spareTight.injury = "Out";
projection.set(spareTight.id, 0);
for (const p of [...rostered, ...FREE]) if (BYE.includes(p.team)) projection.set(p.id, 0);

/** The starters in slot order, by expected points. */
function bestOf(roster, points = (p) => projection.get(p.id)) {
    const left = [...roster].sort((a, b) => points(b) - points(a));
    return SLOTS.map((slot) => {
        const fits = (p) =>
            slot === "FLEX" ? ["RB", "WR", "TE"].includes(p.position) : p.position === slot;
        const at = left.findIndex(fits);
        return [slot, left.splice(at, 1)[0]];
    });
}

/** What each starter scored in a finished week: adds up to the team's score exactly. */
const scored = new Map();
for (let week = 1; week <= DONE; week += 1) {
    for (const t of TEAMS) {
        const starters = bestOf(rosters.get(t.id), (p) => p.perGame);
        const raw = starters.map(([, p]) => p.perGame * between(0.45, 1.55));
        const scale = score(week, t.id) / sum(raw);
        const points = raw.map((x) => round(x * scale));
        points[0] = round(score(week, t.id) - sum(points.slice(1)));
        const inLineup = starters.map(([slot, p], i) => ({ slot, p, points: points[i] }));
        const bench = rosters
            .get(t.id)
            .filter((p) => !starters.some(([, s]) => s === p))
            .map((p) => ({ p, points: round(p.perGame * between(0.2, 1.3)) }));
        scored.set(`${week}:${t.id}`, { starters: inLineup, bench });
    }
}

const weeksTo = (week) => Array.from({ length: week }, (_, i) => i + 1);

/** Every player's season: the points the recaps count, and this week. */
const owners = new Map(TEAMS.flatMap((t) => rosters.get(t.id).map((p) => [p.id, t.id])));
const freeScored = new Map(
    FREE.map((p) => [p.id, weeksTo(DONE).map(() => round(p.perGame * between(0.3, 1.6)))]),
);
const gamesOf = (p) => {
    const team = owners.get(p.id);
    if (team === undefined) return freeScored.get(p.id);
    return weeksTo(DONE).map((w) => {
        const { starters, bench } = scored.get(`${w}:${team}`);
        return [...starters, ...bench].find((line) => line.p === p).points;
    });
};

// ---- Records ----
function recordAfter(week, team) {
    let wins = 0;
    let losses = 0;
    let pointsFor = 0;
    let against_ = 0;
    for (let w = 1; w <= week; w += 1) {
        const own = score(w, team);
        const other = score(w, opponent(w, team));
        if (own > other) wins += 1;
        else losses += 1;
        pointsFor += own;
        against_ += other;
    }
    return { wins, losses, pointsFor: round(pointsFor, 2), pointsAgainst: round(against_, 2) };
}
const standingAfter = (week) =>
    TEAMS.map((t) => ({ id: t.id, ...recordAfter(week, t.id) })).sort(
        (a, b) => b.wins - a.wins || b.pointsFor - a.pointsFor,
    );
const rankAfter = (week, team) => standingAfter(week).findIndex((r) => r.id === team) + 1;

function allPlay(team, weeks) {
    let wins = 0;
    let losses = 0;
    for (const w of weeks)
        for (const other of TEAMS) {
            if (other.id === team) continue;
            if (score(w, team) > score(w, other.id)) wins += 1;
            else losses += 1;
        }
    return { wins, losses };
}

// ---- Lineup and matchup ----
const lineupPlayer = (p) => {
    const projected = projection.get(p.id);
    return {
        playerId: p.id,
        name: p.name,
        position: p.position,
        team: p.team,
        projected,
        low: round(projected * 0.45),
        high: round(projected * 1.65),
        injury: p.injury,
        kickoff: BYE.includes(p.team) ? undefined : SUNDAY,
        counted: null,
    };
};
const best = bestOf(mine);
const bestPoints = round(sum(best.map(([, p]) => projection.get(p.id))));
// The set lineup leaves a better receiver on the bench, so there is one thing to do.
const flexAt = best.findIndex(([slot]) => slot === "FLEX");
const flexBest = best[flexAt][1];
const benched = mine
    .filter((p) => ["RB", "WR", "TE"].includes(p.position) && !best.some(([, s]) => s === p))
    .sort((a, b) => projection.get(b.id) - projection.get(a.id))[1];
const set = best.map(([slot, p], i) => (i === flexAt ? [slot, benched] : [slot, p]));
const setPoints = round(sum(set.map(([, p]) => projection.get(p.id))));
const seat = ([slot, p]) => ({ slot, player: lineupPlayer(p) });
const rival = opponent(WEEK, MINE);
const theirBest = bestOf(rosters.get(rival));
const theirPoints = round(sum(theirBest.map(([, p]) => projection.get(p.id))));
const change = {
    sit: lineupPlayer(benched),
    start: lineupPlayer(flexBest),
    moves: [{ player: lineupPlayer(flexBest), slot: "FLEX" }],
    pointsChange: round(bestPoints - setPoints),
    oddsChange: 0.04,
};
const lineup = {
    week: WEEK,
    team: nameOf(MINE),
    teamId: String(MINE),
    opponent: nameOf(rival),
    opponentId: String(rival),
    opponentPoints: theirPoints,
    pointsSet: setPoints,
    pointsBest: bestPoints,
    oddsSet: 0.52,
    oddsBest: 0.56,
    oddsIfTheyFix: 0.55,
    noOdds: null,
    startersKnown: true,
    fine: false,
    best: best.map(seat),
    setSeats: set.map(seat),
    changes: [change],
    closeCalls: [],
    holes: [],
    upside: null,
    notes: [],
    weeklySource: "sample",
    projectionsAt: READ_AT,
    around: {
        asOf: null,
        before: true,
        idle: [],
        games: TEAMS.filter((t) => t.id < opponent(WEEK, t.id)).map((t) => {
            const side = (id) => ({
                teamId: String(id),
                name: nameOf(id),
                points: null,
                projected: round(sum(bestOf(rosters.get(id)).map(([, p]) => projection.get(p.id)))),
                chance: null,
                left: null,
            });
            return { first: side(t.id), second: side(opponent(WEEK, t.id)) };
        }),
        ranked: [],
    },
};
const sideOut = (id, starters, shown, total) => ({
    teamId: String(id),
    name: nameOf(id),
    shown,
    projected: total,
    scored: null,
    bench: rosters
        .get(id)
        .filter((p) => !starters.some(([, s]) => s === p))
        .map(lineupPlayer),
});
const matchup = {
    week: WEEK,
    current: true,
    mine: sideOut(MINE, set, "set", setPoints),
    theirs: sideOut(rival, theirBest, "assumed", theirPoints),
    seats: set.map(([slot, p], i) => ({
        slot,
        mine: lineupPlayer(p),
        theirs: lineupPlayer(theirBest[i][1]),
    })),
};

/** The other five games' lineups, under the id of each game's first team. */
const matchups = Object.fromEntries(
    lineup.around.games
        .filter((g) => ![g.first.teamId, g.second.teamId].includes(String(MINE)))
        .map((g) => {
            const [a, b] = [Number(g.first.teamId), Number(g.second.teamId)];
            const first = bestOf(rosters.get(a));
            const second = bestOf(rosters.get(b));
            return [
                g.first.teamId,
                {
                    week: WEEK,
                    current: true,
                    mine: sideOut(a, first, "assumed", g.first.projected),
                    theirs: sideOut(b, second, "assumed", g.second.projected),
                    seats: first.map(([slot, p], i) => ({
                        slot,
                        mine: lineupPlayer(p),
                        theirs: lineupPlayer(second[i][1]),
                    })),
                },
            ];
        }),
);

/** The preview behind the matchup card: the same expected points, position by position. */
const atPosition = (starters, position) =>
    round(
        sum(
            starters
                .filter(([, p]) => p.position === position)
                .map(([, p]) => projection.get(p.id)),
        ),
    );
const positions = ["QB", "RB", "WR", "TE"].map((position) => ({
    position,
    mine: atPosition(set, position),
    theirs: atPosition(theirBest, position),
}));
const [edge] = [...positions].sort((x, y) => y.mine - y.theirs - (x.mine - x.theirs));
const preview = {
    state: "preview",
    week: WEEK,
    headline: `${nameOf(MINE)} and ${nameOf(rival)} meet in week ${WEEK}`,
    sentences: [
        `${nameOf(MINE)} is expected to score ${setPoints} and ${nameOf(rival)} ${theirPoints}.`,
        `Your biggest edge is at ${edge.position}: ${edge.mine} against ${edge.theirs}.`,
    ],
    positions,
    me: nameOf(MINE),
    them: nameOf(rival),
    others: [],
    first: null,
    last: null,
    started: false,
    late: false,
    swapOpen: true,
    madeAt: READ_AT,
};

// ---- Waivers ----
const waiverPlayer = (p) => ({
    playerId: p.id,
    name: p.name,
    position: p.position,
    team: p.team,
    injury: p.injury,
    updatedAt: null,
    averaged: false,
    counted: null,
    statusChanged: false,
    perGame: p.perGame,
    projected: projection.get(p.id),
});
const byPoints = (list) => [...list].sort((a, b) => projection.get(b.id) - projection.get(a.id));
const weakest = byPoints(mine.filter((p) => !set.some(([, s]) => s === p))).at(-1);
const adds = byPoints(FREE.filter((p) => ["RB", "WR"].includes(p.position))).slice(0, 2);
const move = (add, gain) => ({
    add: waiverPlayer(add),
    drop: waiverPlayer(weakest),
    toIr: null,
    bid: null,
    gain,
    fromNextWeek: false,
    weeksLeft: 8,
    after: [],
    dropStarts: false,
    overLimit: null,
    addable: "claim",
    claimRuns: "2026-11-11T08:00:00Z",
});
const waivers = {
    week: WEEK,
    season: SEASON,
    budgetLeft: null,
    claimPlace: 4,
    moves: [move(adds[0], 9.4), move(adds[1], 4.1)],
    alerts: [],
    irReturns: [],
    roster: mine.map(waiverPlayer),
    starters: set.map(([, p]) => p.id),
    trending: [],
    trendingAt: null,
    projectionsAt: READ_AT,
    injuriesAt: READ_AT,
    guillotine: null,
    hasDefenders: false,
    keepsPlayers: false,
    linesAt: null,
    lockHold: "",
    lookAgain: null,
    newsWindow: null,
    played: [],
    refreshSeconds: null,
    resting: [],
    smallMoves: false,
    streams: [],
    wednesdayForecast: false,
    weeklySource: "sample",
};
const places = TEAMS.map((t) => t.id).filter((id) => id !== MINE);
places.splice(waivers.claimPlace - 1, 0, MINE);
const waiverMoney = {
    order: "rolling",
    budget: null,
    mine: MINE,
    readAt: READ_AT,
    biggest: [],
    teams: places.map((id, i) => ({ team: id, name: nameOf(id), left: null, place: i + 1 })),
};
/** "Other drops" for each of the two claims: the named drop first, then the rest of the bench. */
const spare = byPoints(mine.filter((p) => !set.some(([, s]) => s === p))).reverse();
const drops = Object.fromEntries(
    waivers.moves.map((m) => [
        m.add.playerId,
        {
            add: m.add,
            week: WEEK,
            weeks: 8,
            projectionsAt: READ_AT,
            reasons: [],
            choices: spare.map((p, i) => ({
                player: waiverPlayer(p),
                gain: round(m.gain - i * 1.4),
                pages: false,
                reason: null,
            })),
        },
    ]),
);
const corrections = {
    changed: false,
    before: score(DONE, MINE),
    after: score(DONE, MINE),
    opponentBefore: score(DONE, opponent(DONE, MINE)),
    opponentAfter: score(DONE, opponent(DONE, MINE)),
};

const lastMine = score(DONE, MINE);
const lastTheirs = score(DONE, opponent(DONE, MINE));
const lastWeek = {
    week: DONE,
    gotThrough: null,
    lastWeek: {
        points: lastMine,
        opponentPoints: lastTheirs,
        won: lastMine > lastTheirs,
        until: "2026-11-12T08:00:00Z",
    },
};
const followed = { week: WEEK, weeks: 8, projectionsAt: READ_AT, players: [] };
const free = {
    week: WEEK,
    weeks: 8,
    projectionsAt: READ_AT,
    position: null,
    inPlay: false,
    positions: ["QB", "RB", "WR", "TE", "K", "DEF"],
    players: byPoints(FREE).map((p) => ({
        player: waiverPlayer(p),
        thisWeek: projection.get(p.id),
        ahead: round(p.perGame * 8),
        gain: null,
        addable: "claim",
        clearsFloor: null,
        drop: null,
        toIr: null,
        kickoff: null,
        state: "unknown",
    })),
};

// ---- Trades ----
const tradeLeague = {
    week: WEEK,
    weeksCounted: 8,
    projectionsAt: READ_AT,
    deadlineWeek: 12,
    deadlineAt: null,
    keepsPlayers: false,
    maxPlayers: 17,
    weeklySource: "sample",
    teams: TEAMS.map((t) => {
        const r = recordAfter(DONE, t.id);
        return {
            teamId: String(t.id),
            label: t.name,
            mine: t.id === MINE,
            record: `${r.wins}-${r.losses}`,
            reserve: [],
            tendency: null,
            players: rosters.get(t.id).map((p) => ({
                playerId: p.id,
                name: p.name,
                position: p.position,
                team: p.team,
                injury: p.injury,
                rosPoints: round(p.perGame * 8),
            })),
        };
    }),
};
const tradeOffers = { available: false, offers: [] };
// One stored idea, so "Find a trade" has something to show. It is an example, not advice.
const partner = TEAMS[2];
const tradePlayer = (p) => ({
    playerId: p.id,
    name: p.name,
    position: p.position,
    team: p.team,
    injury: p.injury,
    rosPoints: round(p.perGame * 8),
});
const tradeIdeas = {
    week: WEEK,
    weeksCounted: 8,
    projectionsAt: READ_AT,
    hidden: false,
    unavailable: null,
    offers: tradeOffers,
    ideas: [
        {
            teamId: String(partner.id),
            label: partner.name,
            tendency: null,
            gives: [tradePlayer(mine[1])],
            gets: [tradePlayer(rosters.get(partner.id)[3])],
            drops: [],
            yourWeekly: 1.8,
            theirWeekly: 0.9,
        },
    ],
};

// ---- The race ----
const luck = {
    weeks: weeksTo(DONE),
    teams: TEAMS.map((t) => {
        const r = recordAfter(DONE, t.id);
        const all = allPlay(t.id, weeksTo(DONE));
        const expected = round(all.wins / 11, 2);
        return {
            team: t.id,
            wins: r.wins,
            losses: r.losses,
            ties: 0,
            pointsFor: r.pointsFor,
            pointsAgainst: r.pointsAgainst,
            expectedWins: expected,
            luck: round(r.wins - expected, 2),
            allPlayWins: all.wins,
            allPlayLosses: all.losses,
            allPlayTies: 0,
            byWeek: weeksTo(DONE).map((w) =>
                round(
                    (score(w, t.id) > score(w, opponent(w, t.id)) ? 1 : 0) -
                        allPlay(t.id, [w]).wins / 11,
                    2,
                ),
            ),
        };
    }),
};
const teamNames = Object.fromEntries(TEAMS.map((t) => [String(t.id), t.name]));
const transactions = {
    season: SEASON,
    mine: MINE,
    readAt: READ_AT,
    weeksGraded: DONE,
    moves: [],
    teams: TEAMS.map((t) => ({ team: t.id, moves: 0, total: 0, trades: 0, waivers: 0 })),
    teamNames,
    luck,
    profiles: [],
    regret: null,
    whatif: null,
};
const mean = (list) => sum(list) / list.length;
const rating = (week, team) => {
    const all = allPlay(team, weeksTo(week));
    return (all.wins / (all.wins + all.losses)) * 100;
};
const powerRank = (week, team) =>
    TEAMS.map((t) => t.id)
        .sort((a, b) => rating(week, b) - rating(week, a) || a - b)
        .indexOf(team) + 1;
const everyScore = weeksTo(DONE).flatMap((w) => TEAMS.map((t) => score(w, t.id)));
const power = {
    week: DONE,
    myTeam: MINE,
    readAt: READ_AT,
    includesPlayoffs: false,
    leagueAveragePoints: round(mean(everyScore)),
    leagueRecentPoints: round(mean(everyScore.slice(-36))),
    teams: TEAMS.map((t) => {
        const points = weeksTo(DONE).map((w) => score(w, t.id));
        const all = allPlay(t.id, weeksTo(DONE));
        let streak = 0;
        const won = (w) => score(w, t.id) > score(w, opponent(w, t.id));
        for (let w = DONE; w >= 1 && won(w) === won(DONE); w -= 1) streak += won(DONE) ? 1 : -1;
        const rank = powerRank(DONE, t.id);
        const previous = powerRank(DONE - 1, t.id);
        return {
            team: t.id,
            name: t.name,
            rank,
            previousRank: previous,
            movement: previous - rank,
            rating: round(rating(DONE, t.id)),
            averagePoints: round(mean(points)),
            recentPoints: round(mean(points.slice(-3))),
            allPlayWins: all.wins,
            allPlayGames: all.wins + all.losses,
            streak,
            history: weeksTo(DONE).map((w) => powerRank(w, t.id)),
            blurb: `Averaging ${round(mean(points))} points a week, and ${round(mean(points.slice(-3)))} over the last three.`,
        };
    }).sort((a, b) => a.rank - b.rank),
};
const strengths = {
    week: DONE,
    weeks: DONE,
    teams: TEAMS.map((t) => ({
        team: t.id,
        positions: ["QB", "RB", "WR", "TE"].map((position) => {
            const total = (id) =>
                mean(
                    weeksTo(DONE).map((w) =>
                        sum(
                            scored
                                .get(`${w}:${id}`)
                                .starters.filter((s) => s.p.position === position)
                                .map((s) => s.points),
                        ),
                    ),
                );
            const order = TEAMS.map((x) => x.id).sort((a, b) => total(b) - total(a));
            return { position, points: round(total(t.id)), place: order.indexOf(t.id) + 1 };
        }),
    })),
};

/** Playoff and title chances after each week, from the record and average score so far:
 * many made-up finishes of the season. */
function chances(week) {
    const made_ = new Map(TEAMS.map((t) => [t.id, { playoffs: 0, title: 0 }]));
    const runs = 3000;
    const strength = new Map(
        TEAMS.map((t) => [t.id, mean(weeksTo(week).map((w) => score(w, t.id)))]),
    );
    for (let run = 0; run < runs; run += 1) {
        const table = TEAMS.map((t) => ({ id: t.id, ...recordAfter(week, t.id) }));
        const game = (id) => strength.get(id) + (random() - 0.5) * 60;
        for (let w = week + 1; w <= REGULAR_WEEKS; w += 1)
            for (const row of table) {
                const other = opponent(w, row.id);
                if (row.id > other) continue;
                const a = game(row.id);
                const b = game(other);
                (a > b ? row : table.find((r) => r.id === other)).wins += 1;
                row.pointsFor += a;
                table.find((r) => r.id === other).pointsFor += b;
            }
        const through = table
            .sort((a, b) => b.wins - a.wins || b.pointsFor - a.pointsFor)
            .slice(0, PLAYOFF_TEAMS);
        for (const row of through) made_.get(row.id).playoffs += 1;
        let alive = through.map((r) => r.id);
        while (alive.length > 1) {
            const byes = alive.length === 6 ? 2 : 0;
            const playing = alive.slice(byes);
            const winners = [];
            for (let i = 0; i < playing.length / 2; i += 1) {
                const a = playing[i];
                const b = playing[playing.length - 1 - i];
                winners.push(game(a) > game(b) ? a : b);
            }
            alive = [...alive.slice(0, byes), ...winners];
        }
        made_.get(alive[0]).title += 1;
    }
    return new Map(
        [...made_].map(([id, c]) => [
            id,
            { playoffs: round(c.playoffs / runs, 3), title: round(c.title / runs, 3) },
        ]),
    );
}
const byWeek = weeksTo(DONE)
    .slice(1)
    .map((w) => ({ week: w, chances: chances(w) }));
const odds = {
    inSeason: true,
    mine: MINE,
    readAt: READ_AT,
    playoffTeams: PLAYOFF_TEAMS,
    regularWeeks: REGULAR_WEEKS,
    weeks: byWeek.map((w) => w.week),
    teams: TEAMS.map((t) => ({
        team: t.id,
        playoffs: byWeek.map((w) => w.chances.get(t.id).playoffs),
        title: byWeek.map((w) => w.chances.get(t.id).title),
    })),
    swings: TEAMS.map((t) => ({
        team: t.id,
        week: DONE,
        change: round(
            byWeek.at(-1).chances.get(t.id).playoffs - byWeek.at(-2).chances.get(t.id).playoffs,
            3,
        ),
    }))
        .sort((a, b) => Math.abs(b.change) - Math.abs(a.change))
        .slice(0, 3),
    teamNames,
    ahead: [],
    bracket: null,
    medianGame: false,
};

const rivalries = {
    myTeam: MINE,
    pairs: [],
    games: 0,
    seasons: 0,
    teams: [],
    teamNames,
    closest: [],
    blowouts: [],
    leftOut: 0,
    readAt: READ_AT,
};

// ---- Week recaps ----
const line = ({ p, points }) => ({
    playerId: p.id,
    name: p.name,
    position: p.position,
    nflTeam: p.team,
    points,
});
function storySide(week, team) {
    const { starters, bench } = scored.get(`${week}:${team}`);
    const record = recordAfter(week, team);
    const extra = Math.max(0, ...bench.map((b) => b.points));
    return {
        team,
        name: nameOf(team),
        points: score(week, team),
        starters: starters.map(line),
        bench: [],
        record: { wins: record.wins, losses: record.losses, ties: 0 },
        bestPoints: null,
        leftOnBench: extra > 25 ? round(extra - 20) : null,
        bestLineupWins: false,
        swap: null,
        aboveMedian: null,
    };
}
function story(week) {
    const games = TEAMS.filter((t) => t.id < opponent(week, t.id))
        .map((t) => {
            const a = t.id;
            const b = opponent(week, a);
            const [first, second] = score(week, a) >= score(week, b) ? [a, b] : [b, a];
            return {
                week,
                first: storySide(week, first),
                second: storySide(week, second),
                winner: first,
                margin: round(score(week, first) - score(week, second), 2),
                playoff: false,
                half: null,
                series: null,
                totalFirst: null,
                totalSecond: null,
            };
        })
        .sort((x, y) => x.margin - y.margin);
    const ids = TEAMS.map((t) => t.id);
    const top = [...ids].sort((a, b) => score(week, b) - score(week, a));
    const entry = (team, points, extra = {}) => ({
        team,
        name: nameOf(team),
        points,
        count: null,
        playerId: null,
        player: null,
        nflTeam: null,
        ...extra,
    });
    const star = ids
        .flatMap((team) => scored.get(`${week}:${team}`).starters.map((s) => ({ team, ...s })))
        .sort((a, b) => b.points - a.points)[0];
    const winners = games.map((g) => g.winner);
    const luckiest = [...winners].sort((a, b) => score(week, a) - score(week, b))[0];
    const losers = games.map((g) => g.second.team);
    const toughest = [...losers].sort((a, b) => score(week, b) - score(week, a))[0];
    const table = standingAfter(week).map((row, at) => ({
        team: row.id,
        name: nameOf(row.id),
        rank: at + 1,
        previousRank: week === 1 ? null : rankAfter(week - 1, row.id),
        record: { wins: row.wins, losses: row.losses, ties: 0 },
        pointsFor: row.pointsFor,
        points: score(week, row.id),
        expectedWins: round(allPlay(row.id, weeksTo(week)).wins / 11, 2),
        luck: round(row.wins - allPlay(row.id, weeksTo(week)).wins / 11, 2),
        race: null,
    }));
    const closest = games[0];
    const headline = `${closest.first.name} edged ${closest.second.name} by ${closest.margin}`;
    const texts = games.map((g, i) => ({
        game: i,
        situation: "",
        headline: `${g.first.name} beat ${g.second.name}`,
        text: `${g.first.name} scored ${g.first.points} and ${g.second.name} scored ${g.second.points}.`,
        players: [],
    }));
    return {
        season: SEASON,
        week,
        finishedWeeks: weeksTo(DONE),
        regularWeeks: REGULAR_WEEKS,
        playoff: false,
        playoffScoresKnown: true,
        playoffTeams: PLAYOFF_TEAMS,
        guillotine: false,
        mine: MINE,
        idle: [],
        median: null,
        readAt: READ_AT,
        games,
        awards: [
            { kind: "high_score", entries: [entry(top[0], score(week, top[0]))] },
            { kind: "low_score", entries: [entry(top.at(-1), score(week, top.at(-1)))] },
            {
                kind: "top_starter",
                entries: [
                    entry(star.team, star.points, {
                        playerId: star.p.id,
                        player: star.p.name,
                        nflTeam: star.p.team,
                    }),
                ],
            },
            { kind: "luckiest_win", entries: [entry(luckiest, score(week, luckiest))] },
            { kind: "toughest_loss", entries: [entry(toughest, score(week, toughest))] },
        ],
        nextGames: ids
            .filter((a) => a < opponent(week + 1, a))
            .map((a) => {
                const b = opponent(week + 1, a);
                const record = (t) => {
                    const r = recordAfter(week, t);
                    return { wins: r.wins, losses: r.losses, ties: 0 };
                };
                return {
                    first: a,
                    firstName: nameOf(a),
                    firstRecord: record(a),
                    second: b,
                    secondName: nameOf(b),
                    secondRecord: record(b),
                    series: null,
                };
            }),
        table,
        recap: {
            record: null,
            ai: "none",
            headline,
            lead: `${nameOf(top[0])} had the week's best score, ${score(week, top[0])}.`,
            watch: null,
            games: texts,
            awards: [`High score: ${nameOf(top[0])}, ${score(week, top[0])}.`],
            chat: `Week ${week}: ${headline}.`,
        },
        written: null,
        champion: null,
        finishes: [],
        gotThrough: null,
        knockedOut: [],
        lastWeek: null,
        teamsLeft: null,
    };
}

// ---- History ----
const total = (team) => recordAfter(DONE, team);
const history = {
    firstSeason: SEASON - 2,
    lastSeason: SEASON - 1,
    myTeam: MINE,
    champions: [
        { season: SEASON - 1, team: 3, former: false },
        { season: SEASON - 2, team: 7, former: false },
    ],
    records: TEAMS.map((t) => {
        const r = total(t.id);
        const wins = r.wins * 3 + (t.id % 4) - 1;
        const losses = 28 - wins;
        return {
            team: t.id,
            wins,
            losses,
            ties: 0,
            seasons: 2,
            season: null,
            pointsPerGame: round(r.pointsFor / DONE - (t.id % 3)),
        };
    }),
    best: null,
    worst: null,
    winningRun: { team: 2, season: SEASON - 1, games: 7 },
    losingRun: { team: 11, season: SEASON - 2, games: 6 },
    teamNames,
};

// ---- Player pages ----
const EVERYONE = [...rostered, ...FREE];
const people = EVERYONE.map((p) => ({
    id: p.id,
    name: p.name,
    position: p.position,
    team: p.team,
    injury: p.injury,
    perGame: p.perGame,
    projected: projection.get(p.id),
    points: gamesOf(p),
    owner: owners.get(p.id) ?? null,
    opponent: BYE.includes(p.team) ? null : against.get(p.team),
}));

// ---- Week by week, Prizes and Your Sunday ----
// Nothing here draws a random number, so the answers above stay as they were.
const teamIds = TEAMS.map((t) => t.id);
const regretWeeks = (team) =>
    weeksTo(DONE).map((week) => {
        const actual = score(week, team);
        const against = score(week, opponent(week, team));
        const best = round(actual + ((team * 7 + week * 3) % 11) * 1.3);
        return {
            week,
            actual,
            best,
            lostWin: actual < against && best > against,
            opponent: opponent(week, team),
            regret: round(best - actual),
        };
    });
const regret = {
    weeks: DONE,
    opponentsKnown: true,
    blunders: [],
    teams: teamIds.map((team) => {
        const weeks = regretWeeks(team);
        const actual = round(sum(weeks.map((w) => w.actual)));
        const best = round(sum(weeks.map((w) => w.best)));
        const winsLost = weeks.filter((w) => w.lostWin).length;
        return { team, actual, best, regret: round(best - actual), winsLost, weeks };
    }),
};

// Prizes, by the server's rules (league_prizes.py): the regular season is still on, so a
// season's prize names who leads it, and each finished week has its winner.
const FEE = 50;
const PRIZES = [
    { kind: "champion", amount: 270 },
    { kind: "second", amount: 120 },
    { kind: "third", amount: 60 },
    { kind: "most_points", amount: 80 },
    { kind: "weekly", amount: 5 },
];
const leaders = (values) => {
    const best = Math.max(...values.map(([, v]) => v));
    return { winners: values.filter(([, v]) => v === best).map(([team]) => team), best };
};
const prizeRow = (kind, amount, more = {}) => ({
    kind,
    amount,
    winners: [],
    week: null,
    open: false,
    value: null,
    margin: null,
    record: null,
    provisional: false,
    ...more,
});
const pointsFor = teamIds.map((team) => [team, recordAfter(DONE, team).pointsFor]);
const most = leaders(pointsFor);
const nextMost = Math.max(
    ...pointsFor.filter(([t]) => !most.winners.includes(t)).map(([, v]) => v),
);
const prizeRows = [
    ...PRIZES.slice(0, 3).map((p) => prizeRow(p.kind, p.amount, { open: true })),
    prizeRow("most_points", 80, {
        open: true,
        winners: most.winners,
        value: most.best,
        margin: round(most.best - nextMost, 2),
    }),
    ...weeksTo(DONE).map((week) => {
        const won = leaders(teamIds.map((team) => [team, score(week, team)]));
        return prizeRow("weekly", 5, { week, winners: won.winners, value: won.best });
    }),
];
const wonBy = new Map();
for (const row of prizeRows)
    if (!row.open)
        for (const team of row.winners)
            wonBy.set(team, (wonBy.get(team) ?? 0) + row.amount / row.winners.length);
const paid = teamIds.slice(0, 10);
const prizes = {
    setup: {
        fee: FEE,
        currency: "$",
        paid,
        prizes: PRIZES,
        playoffWeeks: false,
        finish: { champion: null, second: null, third: null },
    },
    teams: teamIds,
    teamNames,
    rows: prizeRows,
    totals: [...wonBy]
        .sort(([a, x], [b, y]) => y - x || a - b)
        .map(([team, won]) => ({ team, won: round(won, 2) })),
    offered: sum(PRIZES.map((p) => p.amount * (p.kind === "weekly" ? REGULAR_WEEKS : 1))),
    paidIn: FEE * paid.length,
    expectedIn: FEE * teamIds.length,
    finishKnown: false,
};

// This week's NFL games: the pairs the players' "vs" and "@" already name, spread over the
// week's usual times.
const KICKOFFS = [
    ["2026-11-13T01:15:00Z", "Prime Video"],
    ["2026-11-15T14:30:00Z", "NFL Network"],
    ...Array(6).fill([SUNDAY, "CBS"]),
    ...Array(4).fill([SUNDAY, "FOX"]),
    ["2026-11-15T21:05:00Z", "FOX"],
    ["2026-11-15T21:25:00Z", "CBS"],
    ["2026-11-16T01:20:00Z", "NBC"],
    ["2026-11-17T01:15:00Z", "ESPN"],
];
const nflGames = {
    week: WEEK,
    scores: false,
    asOf: null,
    games: CLUBS.map((home, i) => [home, CLUBS[i + 1]])
        .filter(([home], i) => i % 2 === 0 && !BYE.includes(home))
        .map(([home, away], at) => ({
            home,
            away,
            kickoff: KICKOFFS[at][0],
            channel: KICKOFFS[at][1],
            state: "before",
            time: null,
            ball: null,
            redZone: false,
            homeScore: null,
            awayScore: null,
            homeRecord: null,
            awayRecord: null,
        })),
};
const userLeague = {
    leagueId: "100000000000000002",
    name: "Sample League",
    teams: TEAMS.length,
    season: String(SEASON),
    status: "in_season",
    lastSeason: false,
    previousLeagueId: null,
    draftId: null,
    draftStart: null,
    guillotine: false,
    formatName: "redraft",
};

// ---- Write ----
const OUT = resolve(import.meta.dirname, "../src/sample/league");
mkdirSync(OUT, { recursive: true });
const HEAD = "// Made by scripts/sample-league.mjs. Don't edit by hand.\n";
function write(file, answers) {
    const names = [...new Set(answers.map(([, type]) => type.replace("[]", "")))].sort();
    const body = answers
        .map(([name, type, value]) => {
            const shape = type.endsWith("[]") ? `Record<string, ${type.slice(0, -2)}>` : type;
            return `export const ${name} = ${JSON.stringify(value)} satisfies ${shape};\n`;
        })
        .join("\n");
    const imports = `import type { ${names.join(", ")} } from "../../core/api.gen";\n`;
    writeFileSync(resolve(OUT, file), `${HEAD}${imports}\n${body}`);
}
write("week.ts", [
    [
        "format",
        "SleeperLeagueFormat",
        {
            guillotine: false,
            status: "in_season",
            leagueKind: "redraft",
            draftStatus: "complete",
            name: "Sample League",
            hasPlayers: true,
            defenders: 0,
            draftId: null,
            draftSlot: null,
            draftStart: null,
            keepersUnset: false,
            kept: null,
            nothingToDecide: false,
        },
    ],
    ["pictures", "SleeperTeamPictures", { pictures: {} }],
    ["waivers", "WaiverAdvice", waivers],
    ["lastWeek", "LastWeekAnswer", lastWeek],
    ["followed", "FollowedAnswer", followed],
    ["free", "FreePlayersAnswer", free],
]);
write("lineup.ts", [
    ["lineup", "LineupOut", lineup],
    ["matchup", "MatchupOut", matchup],
    ["preview", "PreviewOut", preview],
]);
// Asked for by a tap, so the first tab doesn't carry them.
write("taps.ts", [
    ["waiverMoney", "WaiverMoney", waiverMoney],
    ["drops", "DropChoicesAnswer[]", drops],
    ["corrections", "MatchupChange", corrections],
]);
write("scores.ts", [["matchups", "MatchupOut[]", matchups]]);
write("trade.ts", [
    ["tradeLeague", "TradeLeagueOut", tradeLeague],
    ["tradeOffers", "OffersOut", tradeOffers],
    ["tradeIdeas", "TradeIdeasOut", tradeIdeas],
]);
write("race.ts", [
    ["rivalries", "RivalriesOut", rivalries],
    ["transactions", "TransactionCard", transactions],
    ["power", "PowerRankings", power],
    ["strengths", "StrengthsOut", strengths],
    ["odds", "PlayoffOdds", odds],
]);
write("newest.ts", [
    ["regret", "RegretOut", regret],
    ["prizes", "PrizesOut", prizes],
    ["nflGames", "NflGamesOut", nflGames],
    ["userLeague", "SleeperUserLeague", userLeague],
]);
write("recap.ts", [
    ["stories", "WeekStory[]", Object.fromEntries(weeksTo(DONE).map((w) => [w, story(w)]))],
    ["history", "HistoryOut", history],
]);
console.log(`wrote ${OUT}; ${nameOf(MINE)} plays ${nameOf(rival)} in week ${WEEK}`);
writeFileSync(
    resolve(OUT, "players.ts"),
    `${HEAD}export const teamNames: readonly string[] = ${JSON.stringify(TEAMS.map((t) => t.name))};

export interface SamplePlayer {
  readonly id: string;
  readonly name: string;
  readonly position: "QB" | "RB" | "WR" | "TE" | "K" | "DEF";
  readonly team: string;
  readonly injury: string | null;
  readonly perGame: number;
  readonly projected: number;
  /** Points in each finished week. */
  readonly points: readonly number[];
  /** The number of the team that has him; null when he is free. */
  readonly owner: number | null;
  /** This week's game, "vs KC" or "@ KC"; null on a bye. */
  readonly opponent: string | null;
}

export const people: readonly SamplePlayer[] = ${JSON.stringify(people)};
`,
);

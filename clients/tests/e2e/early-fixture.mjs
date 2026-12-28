// A made-up early picks answer for the browser checks: 40 players, long names, a free agent,
// a new one, moves both ways and yours marked.
const players = Array.from({ length: 40 }, (_, i) => ({
    playerId: `p${i}`,
    name: i === 1 ? "Jaxon Smith-Njigba Worthington III" : `Player Number ${i}`,
    position: ["RB", "WR", "QB", "TE"][i % 4],
    team: i === 2 ? null : "KC",
    age: i === 3 ? null : 24,
    place: i + 1,
    averagePick: i + 1.4,
    positionPlace: 1,
    lastPlace: i === 4 ? null : i + 9,
    lastAveragePick: i === 4 ? null : i + 9.2,
    finish: i === 5 ? null : i + 1,
    weekChange: i % 5 === 0 ? null : (i % 2 === 0 ? 1 : -1) * (i % 7),
}));

export const EARLY_PICKS = {
    season: "2027",
    lastSeason: "2026",
    source: "Sleeper",
    lastRead: true,
    finishFinal: false,
    since: "2026-12-28",
    boardReady: true,
    players,
    risers: players.slice(0, 10),
    fallers: players.slice(10, 20),
    yours: ["p1", "p7"],
};

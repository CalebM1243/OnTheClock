// A made-up league's graded moves (invented teams and players) for the trades page's
// accessibility check and screenshots. Photos point at the two allowed hosts; the
// tests answer those requests themselves, so nothing reaches the internet.
const NAMES = [
    "Sunday Scaries",
    "Gridiron Gurus",
    "Fourth and Long",
    "Waiver Wolves",
    "The Blitzkrieg",
    "Hail Marys",
    "Bench Warmers",
    "Red Zone Kings",
    "Punt Gods",
    "Dynasty Dreamers",
    "Tackle Box",
    "Pocket Presence",
];
const PLAYERS = [
    ["Rivera Stone", "4046"],
    ["Marcus Dell", "6794"],
    ["Tyrell Hobbs", "4881"],
    ["Devon Pryce", "7525"],
    ["Aiden Cross", "8112"],
    ["Jamal Frost", "5849"],
    ["Colt Reyes", "9221"],
    ["Nate Okafor", "6813"],
    ["Silas Boone", "7090"],
    ["Eli Marsh", "4034"],
];
const photo = (id) => `https://sleepercdn.com/content/nfl/players/thumb/${id}.jpg`;
const trail = (first, weeks, perWeek) => {
    let sum = 0;
    return Array.from({ length: weeks - first + 1 }, (_, i) => {
        sum += perWeek * (1 + 0.15 * Math.sin(i + first));
        return Math.round(sum * 10) / 10;
    });
};
const side = (team, gets, gives, first, weeks, perWeek) => {
    const t = trail(first, weeks, perWeek);
    return {
        team,
        gets: gets.map((p) => p[0]),
        gives: gives.map((p) => p[0]),
        getsPhotos: gets.map((p) => photo(p[1])),
        givesPhotos: gives.map((p) => photo(p[1])),
        gain: t[t.length - 1],
        weeks: t.length,
        firstWeek: first,
        trail: t,
        trailWeeks: t.map((_, i) => first + i),
    };
};
const WEEKS = 12;
const trade = (week, a, b, got, gave, pa, pb) => {
    const x = side(a, got, gave, week, WEEKS, pa);
    const y = side(b, gave, got, week, WEEKS, pb);
    const swing = Math.round(Math.abs(x.gain - y.gain) * 10) / 10;
    return {
        kind: "trade",
        week,
        sides: [x, y],
        winner: x.gain === y.gain ? null : x.gain > y.gain ? a : b,
        swing,
    };
};
const pickup = (week, team, got, dropped, perWeek, kind = "waiver") => {
    const s = side(team, [got], dropped ? [dropped] : [], week, WEEKS, perWeek);
    return { kind, week, sides: [s], winner: null, swing: s.gain };
};
const moves = [
    trade(3, 1, 12, [PLAYERS[0]], [PLAYERS[2], PLAYERS[3]], 9, -1.5),
    trade(6, 4, 9, [PLAYERS[1], PLAYERS[4]], [PLAYERS[5]], 4, 1),
    trade(5, 7, 2, [PLAYERS[6]], [PLAYERS[7]], -3, 5),
    trade(8, 10, 5, [PLAYERS[8]], [PLAYERS[9]], 1.2, 1.0),
    pickup(4, 4, PLAYERS[3], PLAYERS[9], 6),
    pickup(2, 1, PLAYERS[7], null, 4.5, "free_agent"),
    pickup(7, 6, PLAYERS[5], PLAYERS[8], 3.2),
    pickup(9, 11, PLAYERS[2], null, -0.5),
].sort((a, b) => Math.abs(b.swing) - Math.abs(a.swing));
const teams = NAMES.map((_, i) => {
    const team = i + 1;
    const mine = moves
        .flatMap((m) => m.sides.map((s) => ({ m, s })))
        .filter((x) => x.s.team === team);
    const sum = (kind) =>
        Math.round(
            mine
                .filter((x) => (x.m.kind === "trade") === (kind === "trade"))
                .reduce((n, x) => n + x.s.gain, 0) * 10,
        ) / 10;
    return {
        team,
        trades: sum("trade"),
        waivers: sum("pickup"),
        total: Math.round((sum("trade") + sum("pickup")) * 10) / 10,
        moves: mine.length,
    };
});
export const TRADES_CARD = {
    moves,
    teams,
    weeksGraded: WEEKS,
    profiles: [],
    teamNames: Object.fromEntries(NAMES.map((n, i) => [String(i + 1), n])),
    readAt: "2026-12-16T01:00:00Z",
};
/** A plain face-less silhouette in place of a headshot (an SVG answer to the photo hosts). */
export const SILHOUETTE =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96"><rect width="96" height="96" fill="#35506b"/><circle cx="48" cy="36" r="17" fill="#9fb6cc"/><path d="M14 96c2-24 18-34 34-34s32 10 34 34z" fill="#9fb6cc"/></svg>';

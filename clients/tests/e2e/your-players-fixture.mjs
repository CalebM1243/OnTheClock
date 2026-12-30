// A made-up Sunday evening for "Your players" (issue #3075): some games over, some on, one
// still to come, over several leagues that score a little differently.

/** Name, position, club, how his game stands, points so far, final score expected. */
const MEN = [
    ["Dak Alder", "QB", "DAL", "done", 21.3, 21.3],
    ["Rico Birch", "RB", "KC", "on", 2.2, 11.8],
    ["Ty Cedar", "RB", "PHI", "ahead", null, 13.2],
    ["Amon-Ra St. Elm", "WR", "DET", "on", 14.6, 21.9, "Questionable"],
    ["Cole Fir", "WR", "CIN", "done", 9.1, 9.1],
    ["Tuck Gorse", "TE", "SF", "ahead", null, 8.4, "Questionable"],
    ["Will Hazel", "WR", "MIA", "ahead", null, 10.7],
    ["Kai Ivy", "K", "BUF", "done", 11, 11],
    ["Pittsburgh Steelers", "DEF", "PIT", "on", 5, 7.9],
    ["Noah Juniper", "RB", "TB", "done", 17.4, 17.4],
    ["Max Kauri", "WR", "LAR", "ahead", null, 6.1, "Out"],
    ["Eli Larch", "QB", "NYG", "ahead", null, 15.9],
    ["Sam Maple", "TE", "DEN", "bye", null, 0],
];
const STARTERS = 9;

const at = (hours) => new Date(Date.now() + hours * 3_600_000).toISOString();

/** `more`: this league scores that much higher; `id`: what its site calls him. */
function man([name, position, team, how, scored, expected, injury = null], more, id) {
    const points = (value) => Math.round((value + (value === 0 ? 0 : more)) * 10) / 10;
    const base = {
        playerId: `${id}${name}`,
        name,
        position,
        team,
        injury,
        projected: injury === "Out" ? 0 : points(expected),
        counted: null,
        low: 0,
        high: 0,
    };
    if (how === "bye") return base;
    const meets = { opponent: "CHI", home: name.length % 2 === 0 };
    if (how === "ahead") return { ...base, meets, low: 3, high: 24, kickoff: at(3) };
    const over = how === "done";
    const game = {
        against: 13,
        asOf: at(0),
        opponent: "CHI",
        points: 17,
        state: over ? "over" : "on",
        time: over ? null : "Q3 4:12",
    };
    const now = points(scored);
    const range = over ? { low: now, high: now } : { low: now, high: now + 14 };
    return { ...base, meets, locked: true, scored: now, before: 9, game, ...range };
}

/** One league's two lineups: `bench` of the usual starters sit here, `against` start for the
 * other team. */
export function sundayMatchup({ site = "sleeper", more = 0, sits = [], against = [] } = {}) {
    const as = (one) => man(one, more, site === "espn" ? "e" : "s");
    const mine = MEN.filter(([name]) => !against.includes(name));
    const starts = mine.filter((one) => MEN.indexOf(one) < STARTERS && !sits.includes(one[0]));
    const theirs = MEN.filter(([name]) => against.includes(name));
    const side = { name: "Them", projected: 100, scored: 40, shown: "set" };
    return {
        week: 10,
        current: true,
        seats: starts.map((one, i) => ({
            slot: one[1],
            mine: as(one),
            theirs: theirs[i] === undefined ? null : as(theirs[i]),
        })),
        mine: { ...side, teamId: "1", bench: mine.filter((m) => !starts.includes(m)).map(as) },
        theirs: { ...side, teamId: "2", bench: [] },
    };
}

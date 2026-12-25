// A small made-up try-draft pack, answered as the server's routes answer
// (backend/src/ontheclock/trydraft/answers.py), for the unit and browser checks.
export const PACK = "0123456789abcdef";

const NAMES = [
    "Ash Barlow",
    "Ben Cardwell",
    "Cal Danvers",
    "Dee Ellery",
    "Eli Farrow",
    "Finn Garner",
    "Gus Hollis",
    "Hal Ibsen",
    "Ira Jessop",
    "Jude Kemble",
    "Kit Larkin",
    "Lou Merritt",
    "Max Norwood",
    "Ned Oakes",
    "Ola Pryce",
    "Pim Quarles",
    "Rex Ridgeway",
    "Sol Tavener",
];
const POSITIONS = ["RB", "WR", "WR", "TE", "RB", "QB"];
const TEAMS = ["SF", "DET", "KC", "BUF", "PHI", "LV"];
const PICKS = [6, 19, 30, 43, 54];

const who = (n) => ({
    playerId: String(1000 + n),
    name: n < NAMES.length ? NAMES[n] : `${NAMES[n % NAMES.length]} ${n}`,
    position: POSITIONS[n % POSITIONS.length],
    nflTeam: TEAMS[n % TEAMS.length],
});
const seen = (n, pickNo) => ({ pickNo, ...who(n) });
const since = (turn) => {
    const from = turn === 0 ? 1 : PICKS[turn - 1] + 1;
    return Array.from({ length: PICKS[turn] - from }, (_, i) => seen(100 + from + i, from + i));
};
/** The four offered at a turn: always the same four names a turn, ours first. */
const offered = (turn) => [0, 1, 2, 3].map((n) => who(turn * 4 + n));
const CHANCES = [0.13, 0.4, 0.24, 0.09];

const mine = (path) =>
    [...path].map((digit, turn) => ({ ...offered(turn)[Number(digit)], pickNo: PICKS[turn] }));

export function board(path) {
    const turn = path.length;
    return {
        pickNo: PICKS[turn],
        round: turn + 1,
        roundPick: turn % 2 === 0 ? 6 : 7,
        since: since(turn),
        team: mine(path),
        openSlots: ["QB", "RB", "WR", "TE", "FLEX", "K", "DEF"],
        orderedBy: "advice",
        choices: offered(turn).map((player, n) => ({
            ...player,
            role: "starter",
            slot: player.position,
            depth: null,
            replaces: null,
            behindBest: n === 0 ? 0 : 12 * n,
            stays: CHANCES[n],
            nextBest: null,
        })),
    };
}

/** `0000` (ours each time) is graded A; a path with a 1 is better, with a 2 is worse. */
export function ending(path) {
    const [grade, playoffs] = path.includes("1")
        ? ["A+", 0.8]
        : path.includes("2")
          ? ["B+", 0.55]
          : ["A", 0.7];
    return {
        since: since(4),
        passed: [...path].flatMap((digit, turn) =>
            offered(turn)
                .map((player, n) => ({ ...player, chance: CHANCES[n], n }))
                .filter(({ n }) => n !== Number(digit))
                .map(({ n, ...player }) => ({
                    ...player,
                    takenAt: n === 1 && turn === 0 ? null : PICKS[turn] + n + 1,
                })),
        ),
        result: {
            grade,
            winRate: 0.6,
            playoffs,
            rank: 3,
            strengths: [],
            weakSpots: [],
            team: mine(path),
        },
    };
}

/** The answer to `GET <pathname>`, or null (the routes' 404). */
export function answer(pathname) {
    if (pathname === "/api/v1/try")
        return { pack: PACK, numbersFrom: "2026-08-22", standsIn: false, board: board("") };
    const found = new RegExp(`^/api/v1/try/${PACK}/([0-3]{1,4})$`).exec(pathname);
    if (found === null) return null;
    return found[1].length < 4 ? board(found[1]) : ending(found[1]);
}

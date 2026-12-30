// Made-up answers for the questions search takes (ask.e2e.mjs): six men, two teams, one league.
const man = (playerId, name, position, team) => ({ playerId, name, position, team });
export const MEN = {
    gibbs: man("9221", "Jahmyr Gibbs", "RB", "DET"),
    bijan: man("9509", "Bijan Robinson", "RB", "ATL"),
    kittle: man("4217", "George Kittle", "TE", "SF"),
    pacheco: man("8205", "Isiah Pacheco", "RB", "KC"),
    tuten: man("12507", "Bhayshul Tuten", "RB", "JAX"),
    aj: man("5859", "A.J. Brown", "WR", "PHI"),
    chaseB: man("11199", "Chase Brown", "RB", "CIN"),
};
export const LEAGUE = "900000000000000001";

const names = () => ({
    players: Object.values(MEN).map((one) => [one.playerId, one.name, one.position, one.team]),
});

const POINTS = { 9221: 19.4, 9509: 18.9, 4217: 12.1, 12507: 8.2, 5859: 14.6, 11199: 15.8 };

function start(query) {
    const players = (query.get("players") ?? "").split(",").map((id) => {
        const who = Object.values(MEN).find((one) => one.playerId === id);
        return {
            ...who,
            projected: POINTS[id] ?? 5,
            counted: null,
            home: true,
            injury: null,
            kickoff: "2026-12-20T18:00:00Z",
            opponent: "CHI",
            rain: null,
            why: null,
        };
    });
    players.sort((a, b) => b.projected - a.projected);
    return { week: 15, message: null, asOf: null, rainPending: false, players };
}

const traded = (one, rosPoints) => ({ ...one, injury: null, rosPoints });
const TEAMS = [
    {
        teamId: "1",
        label: "Your team",
        mine: true,
        players: [traded(MEN.gibbs, 60), traded(MEN.pacheco, 20)],
    },
    {
        teamId: "2",
        label: "Gridiron Gurus",
        mine: false,
        players: [traded(MEN.bijan, 58), traded(MEN.kittle, 36)],
    },
].map((team) => ({ ...team, record: "8-6", reserve: [], tendency: null }));

const side = (team, gives, gets, value) => ({
    teamId: team.teamId,
    label: team.label,
    gives,
    gets,
    value,
    dropped: [],
    starts: [],
    weekly: [],
    lineupBefore: 300,
    lineupAfter: 300 + value,
    lineupDelta: value,
    pointsDelta: value,
    pointsGiven: 60,
    pointsGot: 60 + value,
});

function analysis(asked) {
    const of = (ids) =>
        TEAMS.flatMap((team) => team.players).filter((p) => ids.includes(p.playerId));
    const [a, b] = [of(asked.aGives), of(asked.bGives)];
    return {
        week: 15,
        weeksCounted: 3,
        byesKnown: true,
        projectionsAt: null,
        confidence: { rate: 0.64, favoured: "1", gap: 9, sample: 900 },
        sides: [side(TEAMS[0], a, b, 9.6), side(TEAMS[1], b, a, -4.2)],
    };
}

/** What the server says, or null for an address no question needs. */
export function askAnswer(url, body) {
    const { pathname, searchParams } = new URL(url);
    if (pathname.endsWith("/nfl/players/names")) return names();
    if (pathname.endsWith("/api/v1/start")) return start(searchParams);
    if (pathname.endsWith("/trade-league"))
        return {
            teams: TEAMS,
            week: 15,
            weeksCounted: 3,
            weeklySource: "sleeper",
            maxPlayers: 5,
            keepsPlayers: false,
            projectionsAt: null,
            deadlineAt: null,
            deadlineWeek: null,
        };
    if (pathname.endsWith("/trade-analysis")) return analysis(JSON.parse(body));
    if (pathname.endsWith("/player")) {
        const who = Object.values(MEN).find((one) => one.playerId === searchParams.get("name"));
        const team = TEAMS.find((one) => one.players.some((p) => p.playerId === who.playerId));
        const status = team === undefined ? "free" : team.mine ? "yours" : "taken";
        const owner = status === "taken" ? team.label : null;
        return {
            player: who,
            status,
            owner,
            addable: owner === null ? "now" : null,
            week: 15,
            weeks: [],
        };
    }
    if (pathname.endsWith("/swap")) {
        const named = (key) =>
            Object.values(MEN).find((one) => one.playerId === searchParams.get(key)) ?? null;
        return {
            add: named("add"),
            drop: named("drop"),
            toIr: null,
            addable: "now",
            allowed: true,
            basis: "helper",
            gain: 4.3,
            clearsFloor: true,
            weeks: 3,
            week: 15,
            reasons: [],
            notes: [],
            free: true,
            owner: null,
        };
    }
    if (pathname.endsWith("/owners"))
        return { known: true, readAt: null, players: { 11199: { status: "yours", team: null } } };
    return null;
}

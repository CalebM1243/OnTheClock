// What the nightly ESPN mock draft test (nightly.mjs) checks, as plain functions on
// what it saw: ESPN's own page on one side, OnTheClock's server and panel on the
// other. Kept apart from the browser so tests/espn-live-checks.test.ts can feed them
// recorded and broken boards.
//
// Every problem is one line that starts with its kind ("Board:", "Lag:", "Clock:",
// "Advice:", "Roster:", "Panel:", "Server:", "Room:"): the alert issue groups by it
// (deploy/server_alert.py), so the same trouble two nights running stays one issue.

/** How long a pick may take to reach our server after ESPN's page shows it. The
 * extension hears ESPN's socket, so it is usually under a second; ESPN's own page
 * is polled every 2 s, and a busy runner adds a few. */
export const LAG_LIMIT_SECONDS = 20;

/** A name as both sides can agree on it: no accents, case, dots, apostrophes or
 * suffixes ("Jr.", "III"), and a team defense by its nickname alone (ESPN says
 * "Bears D/ST", Sleeper "Chicago Bears" or "Bears"). */
export function sameName(name) {
    const plain = String(name)
        .normalize("NFKD")
        .replace(/[̀-ͯ]/g, "")
        .toLowerCase()
        .replace(/\bd\/st\b|\bdst\b|\bdefense\b/g, " ")
        .replace(/[^a-z0-9 ]+/g, "")
        .split(/\s+/)
        .filter((word) => word !== "" && !/^(jr|sr|ii|iii|iv|v)$/.test(word));
    return plain.join(" ");
}

/** Whether ESPN's name and ours are the same player. A defense matches on its
 * nickname (the last word), as the two sides spell the city differently. */
export function namesMatch(espnName, ourName, ourPosition = null) {
    const a = sameName(espnName);
    const b = sameName(ourName);
    if (a === b) return true;
    const defense = ourPosition === "DEF" || /d\/st/i.test(String(espnName));
    return defense && a !== "" && b !== "" && a.split(" ").at(-1) === b.split(" ").at(-1);
}

/**
 * ESPN's board against ours, pick by pick.
 * @param {{pickNo: number, name: string}[]} espn picks ESPN's page shows
 * @param {{pickNo: number, name: string, position?: string | null}[]} ours our server's
 * @param {number} [limit]
 * @param {string} [platform] the platform's name in the problem lines
 * @returns {string[]} problems, at most `limit` (and a line saying how many more)
 */
export function compareBoards(espn, ours, limit = 6, platform = "ESPN") {
    const problems = [];
    const byNo = new Map(ours.map((pick) => [pick.pickNo, pick]));
    const espnNos = new Set(espn.map((pick) => pick.pickNo));
    for (const pick of [...espn].sort((x, y) => x.pickNo - y.pickNo)) {
        const mine = byNo.get(pick.pickNo);
        if (mine === undefined) {
            problems.push(
                `Board: pick ${pick.pickNo} (${pick.name}) is on ${platform}'s page but not on our board.`,
            );
        } else if (!namesMatch(pick.name, mine.name, mine.position ?? null)) {
            problems.push(
                `Board: pick ${pick.pickNo} is ${pick.name} on ${platform} but ${mine.name} on our board.`,
            );
        }
    }
    for (const mine of ours) {
        if (!espnNos.has(mine.pickNo) && mine.pickNo <= Math.max(0, ...espnNos)) {
            problems.push(
                `Board: our board has pick ${mine.pickNo} (${mine.name}), which ${platform}'s page doesn't.`,
            );
        }
    }
    if (problems.length > limit) {
        return [
            ...problems.slice(0, limit),
            `Board: and ${problems.length - limit} more differences.`,
        ];
    }
    return problems;
}

/**
 * How late each pick reached our server after ESPN's page showed it.
 * @param {Map<number, number>} espnSeen pick number -> ms when ESPN's page showed it
 * @param {Map<number, number>} oursSeen pick number -> ms when our board had it
 * @param {number} endMs when watching stopped
 * @returns {{problems: string[], worstSeconds: number, medianSeconds: number}}
 */
export function lagReport(
    espnSeen,
    oursSeen,
    endMs,
    limitSeconds = LAG_LIMIT_SECONDS,
    platform = "ESPN",
) {
    const lags = [];
    const late = [];
    for (const [pickNo, shown] of espnSeen) {
        const got = oursSeen.get(pickNo);
        const seconds = Math.max(0, ((got ?? endMs) - shown) / 1000);
        lags.push(seconds);
        if (got === undefined || seconds > limitSeconds)
            late.push([pickNo, seconds, got === undefined]);
    }
    lags.sort((a, b) => a - b);
    const problems = [];
    if (late.length > 0) {
        const [pickNo, seconds, never] = late[0];
        problems.push(
            never
                ? `Lag: pick ${pickNo} never reached our server (${late.length} picks late or missing).`
                : `Lag: pick ${pickNo} reached our server ${seconds.toFixed(0)} s after ${platform} showed it (limit ${limitSeconds} s; ${late.length} picks over).`,
        );
    }
    return {
        problems,
        worstSeconds: lags.at(-1) ?? 0,
        medianSeconds: lags.length === 0 ? 0 : lags[Math.floor(lags.length / 2)],
    };
}

/**
 * What the panel showed on our own turns: it must say so, and offer advice.
 * @param {{pickNo: number, said: string, best: string | null}[]} turns one per turn of
 *   ours: the panel's clock headline then, and the best pick it named (null: none)
 * @param {number} expected how many turns of ours the draft had while watched
 */
export function turnProblems(turns, expected) {
    const problems = [];
    if (expected > 0 && turns.length === 0) {
        problems.push(`Clock: the panel never said it was our turn (${expected} turns of ours).`);
        return problems;
    }
    const missedClock = turns.filter((turn) => !turn.said.includes("You're on the clock"));
    if (missedClock.length > 0) {
        // What the panel said instead is never quoted: it can name another team
        // ("<team> is picking"), and these lines go to the run's summary and a public
        // issue. Only which of the panel's own wordings it was.
        const turn = missedClock[0];
        problems.push(
            `Clock: at our pick ${turn.pickNo} the panel did not say "You're on the clock" (${clockWording(turn.said)}; ${missedClock.length} of ${turns.length} turns).`,
        );
    }
    const noAdvice = turns.filter((turn) => turn.best === null);
    if (noAdvice.length > 0) {
        problems.push(
            `Advice: no best pick on the panel at our pick ${noAdvice[0].pickNo} (${noAdvice.length} of ${turns.length} turns).`,
        );
    }
    return problems;
}

/** Which of the panel's clock wordings `said` is, without any name in it. */
export function clockWording(said) {
    const text = String(said);
    if (text.trim() === "") return "it showed no clock";
    if (/^You're up next/.test(text)) return "it said we are up next";
    if (/^You're up in \d+ picks/.test(text))
        return `it said we are up in ${/\d+/.exec(text)[0]} picks`;
    if (/is picking$/.test(text)) return "it said another team is picking";
    if (/^Draft (paused|hasn't started|in progress)/.test(text))
        return `it said "${/^Draft [a-z' ]+/.exec(text)[0]}"`;
    if (/^You have no picks left/.test(text)) return "it said we have no picks left";
    return "it showed another wording";
}

/**
 * Our team at the end, against ESPN's roster of it.
 * @param {string[]} espnRoster names on ESPN's roster for our team
 * @param {{name: string, position?: string | null}[]} ours our board's picks for our team
 */
export function rosterProblems(espnRoster, ours) {
    if (espnRoster.length === 0)
        return ["Roster: ESPN's page showed no roster for our team (its layout may have changed)."];
    const missing = espnRoster.filter(
        (name) => !ours.some((pick) => namesMatch(name, pick.name, pick.position ?? null)),
    );
    if (missing.length === 0 && ours.length === espnRoster.length) return [];
    return [
        `Roster: ESPN lists ${espnRoster.length} players on our team, our board ${ours.length}; not on ours: ${missing.slice(0, 4).join(", ") || "none"}.`,
    ];
}

/** A secret as it may appear: as given, URL-decoded and URL-encoded (ESPN's espn_s2
 * cookie is URL-encoded, and pages and logs show it either way). */
export function secretForms(secret) {
    if (typeof secret !== "string" || secret === "") return [];
    const forms = new Set([secret, encodeURIComponent(secret)]);
    try {
        forms.add(decodeURIComponent(secret));
    } catch {
        // Not valid URL encoding: only the forms above can appear.
    }
    return [...forms];
}

/** Text with the test account's secrets, and anything shaped like ESPN's account id
 * ({GUID}), taken out: for logs and saved artifacts. */
export function scrub(text, secrets = []) {
    let out = String(text);
    for (const secret of secrets) {
        if (typeof secret === "string" && secret.length >= 6)
            out = out.split(secret).join("[hidden]");
    }
    return out
        .replace(
            /\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?/g,
            "[id]",
        )
        .replace(/espn_s2=[^;\s"']+/gi, "espn_s2=[hidden]")
        .replace(/SWID=[^;\s"']+/gi, "SWID=[hidden]");
}

/**
 * The night's result from everything checked.
 * @param {{skipped?: string | null, problems: string[]}} found
 * @returns {{result: "ok" | "failed" | "skipped", problems: string[], summary: string}}
 */
export function verdict(found) {
    if (found.skipped)
        return { result: "skipped", problems: [], summary: `Skipped: ${found.skipped}` };
    if (found.problems.length > 0) {
        return {
            result: "failed",
            problems: found.problems,
            summary: `Failed: ${found.problems.length} problems`,
        };
    }
    return { result: "ok", problems: [], summary: "Passed" };
}

/**
 * The lobby's rooms worth trying, best first: snake drafts with a seat left, smaller
 * leagues first (a turn of ours comes round sooner), PPR first, then as listed.
 * @param {{name: string, draftType: string, leagueType: string, members: string, link: string}[]} rooms
 */
export function roomsToTry(rooms) {
    const seats = (members) => {
        const found = /^(\d+)\s*\/\s*(\d+)$/.exec(String(members).trim());
        return found === null ? null : { taken: Number(found[1]), size: Number(found[2]) };
    };
    return rooms
        .map((room, index) => ({ room, index, seats: seats(room.members) }))
        .filter(
            ({ room, seats: s }) =>
                /^snake$/i.test(room.draftType.trim()) &&
                /waitingroom\?leagueId=\d+/.test(room.link) &&
                s !== null &&
                s.taken < s.size,
        )
        .sort(
            (a, b) =>
                a.seats.size - b.seats.size ||
                Number(!/ppr/i.test(a.room.leagueType)) - Number(!/ppr/i.test(b.room.leagueType)) ||
                a.index - b.index,
        )
        .map(({ room }) => room);
}

/** Whether the lobby is the signed-out one: its room links go to ESPN's sign-up page. */
export function signedOut(rooms) {
    return rooms.length > 0 && rooms.every((room) => /\/welcome\b/.test(room.link));
}

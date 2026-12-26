// What the Sleeper mock draft rehearsal (rehearsal.mjs) checks that the ESPN test
// doesn't, as plain functions on what it saw, so tests/sleeper-live-checks.test.ts can
// feed them good and broken runs. The board, lag and turn checks are the ESPN test's
// own (../espn-live/checks.mjs), with "Sleeper" in their lines.
//
// Every problem is one line that starts with its kind ("Socket:", "Feed:", "Block:"),
// like the ESPN test's lines.

/** How long a pick may take to reach our server after Sleeper made it. The page's
 * socket tells the extension at once, which reads the picks and feeds them within a
 * second or two; without that word the extension's next routine read is up to 10 s
 * away (HEARTBEAT_MS in src/core/sleeper-feed.ts), so a broken page tap shows here too. */
export const SLEEPER_LAG_LIMIT_SECONDS = 6;

/** The share of the page socket's picks (and auction nominations) the extension's page
 * tap must notice. Two picks within 250 ms count as one hint (HINT_GAP_MS), which the
 * rehearsal never plays, so anything under all of them is a tap that stopped hearing. */
export const SOCKET_SHARE = 0.9;

/** How long after a nomination the panel may take to show the player on the block. The
 * page's socket shows him at once; the server's word comes every 2.5 s or so. */
export const BLOCK_LIMIT_SECONDS = 8;

/** The most of the players put up that the block card may show without a name ("Not on
 * your sheet": the advice has no row for him). A few lesser players are; most not. */
export const UNNAMED_SHARE = 0.3;

/**
 * Did the extension's page tap hear the draft page's socket?
 * @param {{picks: number, blocks: number}} announced what the socket said: picks made,
 *   and (in an auction) players put up for bids
 * @param {{hints: number, blocks: number}} heard what the tap passed on: pick hints,
 *   and the distinct players it said were on the block
 */
export function socketProblems(announced, heard) {
    const problems = [];
    if (announced.picks > 0 && heard.hints < Math.ceil(announced.picks * SOCKET_SHARE)) {
        problems.push(
            `Socket: Sleeper's draft page announced ${announced.picks} picks on its socket, but the extension's page tap noticed ${heard.hints}: Sleeper may have changed its page's socket (src/extension/sleeper-tap.ts).`,
        );
    }
    if (announced.blocks > 0 && heard.blocks < Math.ceil(announced.blocks * SOCKET_SHARE)) {
        problems.push(
            `Socket: Sleeper's draft page put ${announced.blocks} players up for bids on its socket, but the extension's page tap passed on ${heard.blocks}: Sleeper may have changed its page's socket (src/core/auction-block.ts).`,
        );
    }
    return problems;
}

/**
 * Did the extension feed the draft to our server (PR 267), so that the server needn't
 * read Sleeper itself?
 * @param {{browser: {picks: number}, server: {picks: number}}} reads Sleeper's picks
 *   read by the browser (the extension) and by our server
 * @param {number} minutes how long the draft was watched
 * @param {boolean} [auction] an auction (the server checks a fed auction more often)
 */
export function feedProblems(reads, minutes, auction = false) {
    if (reads.browser.picks === 0) {
        return ["Feed: the extension never read Sleeper's picks, so it fed our server nothing."];
    }
    // A fed draft is checked against Sleeper about once a minute (twice in an
    // auction), plus the reads that start the feed; a server that polls by itself
    // reads every few seconds.
    const allowed = Math.ceil(4 + minutes * (auction ? 4 : 2));
    if (reads.server.picks > allowed) {
        return [
            `Feed: our server read Sleeper's picks itself ${reads.server.picks} times in ${minutes.toFixed(1)} min (at most ${allowed} for a draft the extension feeds): the extension's feed isn't reaching it.`,
        ];
    }
    return [];
}

/**
 * What the panel's "On the block" card showed for each player put up for bids.
 * @param {{pickNo: number, name: string, seconds: number | null, verdict: string, unnamed?: boolean}[]} lots
 *   per nomination watched: the player's name, how long the panel took to show him
 *   (null: it never did), the card's verdict line then, and whether the card showed
 *   him as "A player not on our list" (a player the advice has no row for) instead of by name
 */
export function blockProblems(lots, limitSeconds = BLOCK_LIMIT_SECONDS) {
    if (lots.length === 0) return [];
    const problems = [];
    const never = lots.filter((lot) => lot.seconds === null);
    if (never.length > 0) {
        problems.push(
            `Block: the panel never showed ${never[0].name} on the block (${never.length} of ${lots.length} players put up).`,
        );
    }
    const slow = lots.filter((lot) => lot.seconds !== null && lot.seconds > limitSeconds);
    if (slow.length > 0) {
        problems.push(
            `Block: the panel showed ${slow[0].name} on the block ${slow[0].seconds.toFixed(1)} s after the nomination (limit ${limitSeconds} s; ${slow.length} of ${lots.length}).`,
        );
    }
    const unnamed = lots.filter((lot) => lot.seconds !== null && lot.unnamed === true);
    if (unnamed.length > lots.length * UNNAMED_SHARE) {
        problems.push(
            `Block: the panel named only ${lots.length - unnamed.length - never.length} of ${lots.length} players put up; ${unnamed.length} showed as "A player not on our list" (first: ${unnamed[0].name}).`,
        );
    }
    const noVerdict = lots.filter((lot) => lot.seconds !== null && lot.verdict.trim() === "");
    if (noVerdict.length > 0) {
        problems.push(
            `Block: no bid advice on the block card for ${noVerdict[0].name} (${noVerdict.length} of ${lots.length}).`,
        );
    }
    return problems;
}

/**
 * Our board's prices against Sleeper's, in an auction.
 * @param {{pickNo: number, amount: number | null}[]} truth the stand-in's sales
 * @param {{pickNo: number, amount: number | null}[]} ours our server's board
 */
export function priceProblems(truth, ours) {
    const byNo = new Map(ours.map((pick) => [pick.pickNo, pick]));
    const wrong = truth.filter(
        (pick) => byNo.has(pick.pickNo) && byNo.get(pick.pickNo).amount !== pick.amount,
    );
    if (wrong.length === 0) return [];
    const first = wrong[0];
    return [
        `Board: pick ${first.pickNo} sold for $${first.amount} on Sleeper but $${byNo.get(first.pickNo).amount ?? "?"} on our board (${wrong.length} prices differ).`,
    ];
}

/** The fields of a pick in Sleeper's API that the extension and our server read. */
const PICK_FIELDS = ["pick_no", "player_id", "draft_slot", "round", "metadata"];
const NAME_FIELDS = ["first_name", "last_name", "position"];

/**
 * Sleeper's own board, from its API's answer for a draft's picks, read by the test
 * itself (never by our code, so a mistake of ours can't hide itself), with a line for
 * each field our side reads that the answer no longer has.
 * @param {unknown[]} raw `GET /v1/draft/<id>/picks`
 * @returns {{picks: {pickNo: number, name: string, position: string, slot: number}[], problems: string[]}}
 */
export function truthFromApi(raw) {
    const problems = [];
    const missing = new Set();
    for (const pick of raw) {
        for (const field of PICK_FIELDS)
            if (pick === null || typeof pick !== "object" || !(field in pick)) missing.add(field);
        for (const field of NAME_FIELDS)
            if (typeof pick?.metadata?.[field] !== "string") missing.add(`metadata.${field}`);
    }
    if (missing.size > 0) {
        problems.push(
            `API: Sleeper's picks no longer carry ${[...missing].join(", ")}: Sleeper changed its API (the extension and our server read these).`,
        );
        return { picks: [], problems };
    }
    const picks = raw.map((pick) => ({
        pickNo: Number(pick.pick_no),
        name: `${pick.metadata.first_name} ${pick.metadata.last_name}`.trim(),
        position: pick.metadata.position,
        slot: Number(pick.draft_slot),
    }));
    return { picks, problems };
}

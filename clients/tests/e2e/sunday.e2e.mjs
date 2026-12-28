// Sunday on the TV (issue #2150): 8 to 20 teams on a 720p and a 1080p screen with nothing
// cut off and no text under 2.2% of the height, a plain list on a phone, and the buttons
// away after a minute. The league is made up; nothing leaves this computer.
// Run after `npm run build:dashboard`: `node tests/e2e/sunday.e2e.mjs`.
// OTC_SHOTS=<folder> saves pictures.
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const shots = process.env.OTC_SHOTS;
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

const NAMES = [
    "Gravy Boat",
    "Sunday Scaries",
    "Fourth and Long",
    "Waiver Wolves",
    "The Longest Team Name Anyone Ever Typed",
    "Punt Intended",
    "Couch Coordinators",
    "Red Zone Regulars",
    "Bench Warmers United",
    "Kneel Down Kings",
];
const side = (id, points, left, chance) => ({
    teamId: String(id),
    name: id <= NAMES.length ? NAMES[id - 1] : `Team ${id}`,
    points,
    left,
    projected: null,
    chance,
});
function around(teams) {
    const games = [];
    for (let at = 0; at < teams / 2; at += 1) {
        const chance = Math.round((0.91 - at * 0.045) * 100) / 100;
        games.push({
            first: side(at * 2 + 1, 104.62 - at * 3.1, at % 4, chance),
            second: side(at * 2 + 2, 98.4 - at * 4.3, (at + 2) % 4, 1 - chance),
        });
    }
    return { games, ranked: [], idle: [], asOf: null, before: false };
}
const lineup = (teams) => ({
    week: 16,
    team: "Gravy Boat",
    teamId: "1",
    opponent: "Sunday Scaries",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: true,
    oddsSet: null,
    oddsBest: null,
    oddsIfTheyFix: null,
    pointsSet: 100,
    pointsBest: 100,
    opponentPoints: 90,
    holes: [],
    changes: [],
    upside: null,
    closeCalls: [],
    best: [],
    projectionsAt: null,
    weeklySource: "sleeper",
    around: around(teams),
});

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/sunday/index.html`;
const browser = await launchBrowser();

async function open(teams, width, height, { scheme = "dark", clock = false } = {}) {
    const touch = width < 700;
    const context = await browser.newContext({
        viewport: { width, height },
        colorScheme: scheme,
        bypassCSP: true, // the accessibility checker is put into the page
        hasTouch: touch,
        isMobile: touch,
        deviceScaleFactor: shots ? 2 : 1,
    });
    await context.addInitScript(() => {
        globalThis.localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "123456789012345678", username: "someone" }),
        );
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/api/**", (route) => {
        const path = new globalThis.URL(route.request().url()).pathname;
        if (path.endsWith("/lineup")) return route.fulfill({ json: lineup(teams) });
        return route.fulfill({ status: 404, json: {} });
    });
    if (clock) await page.clock.install();
    await page.goto(url);
    await page.locator(".osu-card").first().waitFor({ timeout: 15_000 });
    return { context, page, errors };
}

/** What sticks out of the screen or its own card, and the smallest text drawn. */
const measure = () => {
    const out = [];
    let smallest = Infinity;
    const { innerWidth, innerHeight, document } = globalThis;
    for (const element of document.querySelectorAll(".osu-stage *")) {
        const box = element.getBoundingClientRect();
        if (box.width === 0) continue;
        const card = element.closest(".osu-card")?.getBoundingClientRect();
        const past = (frame) =>
            box.right > frame.right + 1 ||
            box.bottom > frame.bottom + 1 ||
            box.left < frame.left - 1 ||
            box.top < frame.top - 1;
        const screen = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
        if (past(screen) || (card && past(card))) {
            out.push(`${element.className} ${element.textContent}`.slice(0, 60));
        }
        const text = [...element.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
        if (text) {
            const stage = document.querySelector(".osu-stage");
            const scale = new globalThis.DOMMatrix(globalThis.getComputedStyle(stage).transform).a;
            smallest = Math.min(
                smallest,
                parseFloat(globalThis.getComputedStyle(element).fontSize) * (scale || 1),
            );
        }
    }
    return { out, share: smallest / innerHeight };
};

try {
    for (const [width, height] of [
        [1280, 720],
        [1920, 1080],
    ]) {
        for (const teams of [8, 12, 16, 20]) {
            const { context, page, errors } = await open(teams, width, height);
            const at = `${teams} teams at ${width} x ${height}`;
            const turns = teams >= 18 ? 2 : 1;
            const cards = await page.locator(".osu-card").count();
            check(cards === (turns === 1 ? teams / 2 : 6), `${at}: the games are there`, cards);
            const { out, share } = await page.evaluate(measure);
            check(out.length === 0, `${at}: nothing cut off`, out);
            check(share >= 0.022, `${at}: the smallest text is 2.2% of the height`, share);
            check(errors.length === 0, `${at}: no errors`, errors);
            if (shots) await page.screenshot({ path: join(shots, `${teams}-${height}.png`) });
            await context.close();
        }
    }

    for (const scheme of ["dark", "light"]) {
        const { context, page } = await open(12, 1280, 720, { scheme });
        const problems = await axeProblems(page);
        check(problems.length === 0, `${scheme}: nothing for a screen reader to trip on`, problems);
        if (shots && scheme === "light") {
            await page.screenshot({ path: join(shots, "12-light.png") });
        }
        await context.close();
    }

    const tv = await open(12, 1280, 720, { clock: true });
    await tv.page.clock.fastForward("01:05");
    check(
        !(await tv.page.getByText("Back to League").isVisible()),
        "the buttons are away after a minute",
    );
    await tv.page.mouse.move(100, 100);
    await tv.page.mouse.move(200, 200);
    check(
        await tv.page.getByText("Back to League").isVisible(),
        "they come back when the mouse moves",
    );
    await tv.context.close();

    const { context, page, errors } = await open(12, 390, 844);
    const wide = await layoutProblems(page, "#app", 390);
    check(wide.length === 0, "phone: nothing wider than the screen", wide);
    const small = await targetProblems(page, ".osu", true);
    check(small.length === 0, "phone: taps are big enough", small);
    check(await page.getByText("Better on a big screen.").isVisible(), "phone: says so");
    const problems = await axeProblems(page);
    check(problems.length === 0, "phone: nothing for a screen reader to trip on", problems);
    check(errors.length === 0, "phone: no errors", errors);
    if (shots) await page.screenshot({ path: join(shots, "phone.png") });
    await context.close();
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);

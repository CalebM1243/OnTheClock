// Player news and its three views (#3008) in a real browser: each opens by its address, the
// choices change the address, Back and reload open the same view, and the old addresses of
// Who went where and Depth chart watch lead to it.
//
//   npm run build:dashboard && node tests/e2e/player-news.e2e.mjs [folder for pictures]
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { headline } from "./newer-answers.mjs";

const player = (playerId, name) => ({ playerId, name, position: "RB" });
const NOW = Date.parse("2027-03-15T15:00:00Z");
const ray = { ...player("1", "Ray Mover"), espnId: 1, team: "KC" };
const ANSWERS = {
    "/api/v1/today": {
        today: "2027-03-15",
        days: 7,
        missing: [],
        rows: [
            {
                ...player("1", "Ray Mover"),
                day: "2027-03-14",
                espnId: 1,
                team: "KC",
                known: true,
                facts: [{ kind: "club", before: "NYJ", after: "KC" }],
            },
        ],
    },
    "/api/v1/headlines": {
        lastRead: "2027-03-15T14:50:00Z",
        next: "2027-03-13T12:00:00+00:00",
        headlines: [
            headline(1, "Ray Mover signs with the Chiefs on a two-year deal", [ray], 2, NOW),
            headline(
                2,
                "Why the Chiefs gave Ray Mover a two-year deal, what it means for everyone else " +
                    "in their backfield, and who is next to go before the draft in April",
                [ray],
                5,
                NOW,
            ),
            ...["Bo Kettering", "Amari Stonebridge", "Cal Marsh"].map((name, i) =>
                headline(
                    3 + i,
                    `${name} is back at work and expects to be ready for the summer, he says`,
                    [{ ...player(String(10 + i), name), espnId: null, team: "DEN" }],
                    7 + i * 4,
                    NOW,
                ),
            ),
        ],
    },
    "/api/v1/club-changes": {
        since: "2027-03-01",
        season: 2026,
        changes: [
            {
                ...player("1", "Ray Mover"),
                day: "2027-03-14",
                before: "NYJ",
                after: "KC",
                points: 182.4,
                place: 12,
                targetShare: 0.12,
                carryShare: 0.4,
            },
        ],
    },
    "/api/v1/depth-changes": {
        since: "2027-03-01",
        changes: [
            {
                ...player("2", "Deke Chart"),
                day: "2027-03-14",
                club: "KC",
                wasClub: "DAL",
                before: 2,
                after: 1,
            },
        ],
    },
};

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;

async function visit(width, scheme) {
    const context = await browser.newContext({
        viewport: { width, height: 900 },
        colorScheme: scheme,
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    await page.clock.setFixedTime(NOW);
    await page.addInitScript(() => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
    });
    let over = false;
    // The built files have no /app/ before them here.
    await page.route(`${base}/**`, async (route) => {
        const url = new URL(route.request().url());
        const answer = ANSWERS[url.pathname];
        if (answer !== undefined) return route.fulfill({ json: answer });
        if (url.pathname.startsWith("/api/")) return route.fulfill({ json: [] });
        if (url.pathname.startsWith("/app/")) {
            const to = `${base}${url.pathname.slice("/app".length)}${url.search}`;
            if (route.request().isNavigationRequest()) {
                return route.fulfill({ status: 302, headers: { Location: to } });
            }
            try {
                return await route.fulfill({ response: await route.fetch({ url: to }) });
            } catch (error) {
                if (!over) throw error;
                return undefined;
            }
        }
        return route.continue();
    });
    const close = async () => {
        over = true;
        await context.close();
    };
    return { page, close };
}

const chosen = (page) =>
    page.locator(".ot-news-views a[aria-current]").textContent({ timeout: WAIT });
const there = async (page, text, view, what) => {
    await page.getByText(text).first().waitFor({ timeout: WAIT });
    check((await chosen(page)) === view, `${what}: ${view} is chosen`);
};

/** A title opens the story in a new tab, his face opens him, and "1 more" the rest. */
async function headlines(page, width) {
    const title = page.getByRole("link", { name: /^Ray Mover signs/ });
    const at = await title.boundingBox();
    check(at !== null && at.height >= 24, `${width} px: a headline is big enough to tap`);
    let asked = "";
    await page.context().route("https://www.si.com/**", (route) => {
        asked = route.request().url();
        return route.fulfill({ contentType: "text/html", body: "<p>The story</p>" });
    });
    const [story] = await Promise.all([page.waitForEvent("popup"), title.click()]);
    await story.getByText("The story").waitFor({ timeout: WAIT });
    check(asked === "https://www.si.com/nfl/made-up-1", `${width} px: the story opens`);
    check(await story.evaluate(() => globalThis.opener === null), "it can't reach this page");
    await story.close();
    check(page.url().endsWith("/today/"), `${width} px: the news stays open`);
    await page.getByRole("button", { name: "1 more about Ray Mover" }).click();
    const long = page.getByRole("link", { name: /^Why the Chiefs/ });
    const lines = await long.evaluate((e) => {
        const line = Number.parseFloat(globalThis.getComputedStyle(e).lineHeight);
        return Math.round(e.firstElementChild.getBoundingClientRect().height / line);
    });
    check(lines <= 2, `${width} px: a long title takes two lines, not ${lines}`);
    await page.getByRole("button", { name: "Bo Kettering", exact: false }).first().click();
    await page.getByRole("dialog").waitFor({ timeout: WAIT });
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "hidden", timeout: WAIT });
}

try {
    for (const width of [390, 1366]) {
        const { page, close } = await visit(width, "dark");
        await page.goto(`${base}/today/`);
        await there(page, "Ray Mover", "All news", `${width} px`);
        await headlines(page, width);
        await page.getByRole("link", { name: "Moves", exact: true }).click();
        await there(page, "1 move.", "Moves", `${width} px, pressed`);
        check(page.url().endsWith("/today/?view=moves"), "the address says Moves");
        await page.getByRole("link", { name: "Depth charts", exact: true }).click();
        await there(page, "Deke Chart", "Depth charts", `${width} px, pressed`);
        await page.reload();
        await there(page, "Deke Chart", "Depth charts", `${width} px, reloaded`);
        await page.goBack();
        await there(page, "1 move.", "Moves", `${width} px, Back`);
        await page.goto(`${base}/moves/`);
        await there(page, "1 move.", "Moves", `${width} px, old address`);
        check(page.url().endsWith("/today/?view=moves"), "Who went where leads to Moves");
        await page.goto(`${base}/depth-watch/?club=KC&days=30`);
        await there(page, "Deke Chart", "Depth charts", `${width} px, old address`);
        check(page.url().endsWith("?view=depth&club=KC&days=30"), "the team and days go along");
        check(
            (await page.getByLabel("Club").inputValue()) === "KC",
            "the team asked for is chosen",
        );
        const link = await page.getByRole("link", { name: "Who went where" }).boundingBox();
        check(link !== null && link.height >= 24, `${width} px: the link is big enough to tap`);
        const wide = await page.evaluate(() => {
            const { scrollWidth, clientWidth } = globalThis.document.documentElement;
            return scrollWidth - clientWidth;
        });
        check(wide <= 0, `${width} px: nothing runs off to the side`);
        await close();
    }
    if (pictures !== undefined) {
        for (const width of [390, 1440]) {
            for (const scheme of ["dark", "light"]) {
                const { page, close } = await visit(width, scheme);
                for (const [view, text] of [
                    ["", "Ray Mover"],
                    ["?view=moves", "1 move."],
                    ["?view=depth", "Deke Chart"],
                ]) {
                    await page.goto(`${base}/today/${view}`);
                    await page.getByText(text).first().waitFor({ timeout: WAIT });
                    const name = view === "" ? "all" : view.slice("?view=".length);
                    await page.screenshot({
                        path: join(pictures, `${name}-${width}-${scheme}.png`),
                        fullPage: true,
                    });
                }
                await close();
            }
        }
    }
} finally {
    await browser.close();
    server.close();
}
console.log("e2e: player-news ok");

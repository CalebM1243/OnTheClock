// The home-screen app (#1189) in a real Chromium: the browser accepts the manifest from
// whichever page it is added, the press-and-hold menu's entries open the right tabs, and on
// a phone with a notch and a home bar (made-up insets) no text or button lies under them.
//
//   npm run build:dashboard && node tests/e2e/phone-app.e2e.mjs [screenshot-dir]
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is
// stopped after two minutes.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { practicePlayers, practiceState } from "./league-fixture.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dist = join(root, "dist/dashboard");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const shots = process.argv[2];
const TOKEN = "e2e-token-0123456789";
/** An iPhone's notch and home bar, held upright and on its side. */
const HELD = [
    { name: "upright", viewport: PHONE.viewport, insets: { top: 47, bottom: 34 } },
    {
        name: "sideways",
        viewport: { width: 844, height: 390 },
        insets: { left: 47, right: 47, bottom: 21 },
    },
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** The pages of the built app the insets are checked on, and how each is brought up. */
const PAGES = {
    league: { path: "/league/index.html", ready: ".ots-card" },
    draft: {
        path: "/index.html?draft=123",
        ready: ".otc",
        kept: { "ontheclock.dashboard.v1": JSON.stringify({ token: TOKEN }) },
    },
    practice: {
        path: "/practice/index.html",
        ready: ".otp-advice .otc-body",
        kept: { "ontheclock.practice.v1": practiceState().draftId },
    },
    guide: { path: "/guide/index.html", ready: "main h1" },
};

async function open(browser, base, what, held) {
    const context = await browser.newContext({ ...PHONE, viewport: held.viewport });
    context.setDefaultTimeout(WAIT);
    await context.addInitScript((kept) => {
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, what.kept ?? {});
    const page = await context.newPage();
    await page.route("**/api/v1/practice/**", (route) =>
        json(
            route,
            route.request().url().endsWith("/players") ? practicePlayers() : practiceState(),
        ),
    );
    const session = await context.newCDPSession(page);
    await session.send("Emulation.setSafeAreaInsetsOverride", { insets: held.insets });
    await page.goto(`${base}${what.path}`);
    await page.locator(what.ready).first().waitFor();
    return { context, page, session };
}

/** Text and controls that are shown but lie under an inset: at the top of the page for the
 * top edge and the sides, and scrolled to its end for the bottom. */
async function under(page, insets) {
    const found = () =>
        page.evaluate(
            ({ top = 0, right = 0, bottom = 0, left = 0, atEnd }) => {
                const lines = [];
                const scrolls = (element) => {
                    for (let box = element.parentElement; box !== null; box = box.parentElement) {
                        const style = globalThis.getComputedStyle(box);
                        if (/auto|scroll/.test(style.overflowX + style.overflowY))
                            if (box !== document.scrollingElement) return box;
                    }
                    return null;
                };
                for (const element of document.querySelectorAll("body *")) {
                    const control = element.matches("button, a, input, select, summary");
                    const words = [...element.childNodes].some(
                        (node) => node.nodeType === 3 && node.textContent.trim() !== "",
                    );
                    if (!control && !words) continue;
                    if (!element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }))
                        continue;
                    const box = element.getBoundingClientRect();
                    // Text for screen readers alone is a 1 px box; what's off screen isn't seen.
                    if (box.width <= 1 || box.height <= 1 || box.bottom <= 0) continue;
                    if (box.top >= globalThis.innerHeight || box.left >= globalThis.innerWidth)
                        continue;
                    // Inside a box that scrolls by itself, the box's own edges are what count.
                    const own = scrolls(element)?.getBoundingClientRect() ?? box;
                    const seen = {
                        top: Math.max(box.top, own.top),
                        bottom: Math.min(box.bottom, own.bottom),
                        left: Math.max(box.left, own.left),
                        right: Math.min(box.right, own.right),
                    };
                    if (seen.bottom <= seen.top || seen.right <= seen.left) continue;
                    const where = `${element.tagName} "${element.textContent.trim().slice(0, 30)}"`;
                    if (seen.left < left - 1) lines.push(`${where} is under the left edge`);
                    if (seen.right > globalThis.innerWidth - right + 1)
                        lines.push(`${where} is under the right edge`);
                    if (!atEnd && seen.top < top - 1) lines.push(`${where} is under the top`);
                    if (atEnd && seen.bottom > globalThis.innerHeight - bottom + 1)
                        lines.push(`${where} is under the home bar`);
                }
                return lines;
            },
            { ...insets, atEnd: end },
        );
    let end = false;
    const lines = await found();
    end = true;
    await page.evaluate(() => globalThis.scrollTo(0, document.scrollingElement.scrollHeight));
    lines.push(...(await found()));
    await page.evaluate(() => globalThis.scrollTo(0, 0));
    return lines;
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
const { server } = standInServer(recorded, { staticDir: dist, notes: [] });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
const folders = await serve(dist); // answers /league/ with its page, as the backend does
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const name of ["league", "guide", "practice"]) {
        const { context, page, session } = await open(browser, base, PAGES[name], HELD[0]);
        const manifest = await session.send("Page.getAppManifest");
        check(
            manifest.url.endsWith("/manifest.webmanifest") && manifest.errors.length === 0,
            `${name}: the browser reads the manifest without errors`,
        );
        const { installabilityErrors } = await session.send("Page.getInstallabilityErrors");
        // A test profile is a private window, which can never install anything.
        const errors = installabilityErrors.filter((error) => error.errorId !== "in-incognito");
        check(
            errors.length === 0,
            `${name}: it can be installed (${errors.map((e) => e.errorId).join(", ")})`,
        );
        await page.close();
        await context.close();
    }

    for (const held of HELD) {
        for (const [name, what] of Object.entries(PAGES)) {
            const { context, page } = await open(browser, base, what, held);
            await page.waitForTimeout(300);
            if (shots) await page.screenshot({ path: join(shots, `${name}-${held.name}.png`) });
            const lines = await under(page, held.insets);
            check(
                lines.length === 0,
                `${name}, ${held.name}: nothing under the notch or home bar ${lines.slice(0, 5).join("; ")}`,
            );
            await context.close();
        }
    }

    const { shortcuts } = JSON.parse(readFileSync(join(dist, "manifest.webmanifest"), "utf8"));
    const from = `http://127.0.0.1:${folders.address().port}/`;
    for (const { name, url } of shortcuts) {
        const context = await browser.newContext(PHONE);
        context.setDefaultTimeout(WAIT);
        await context.addInitScript(
            ([league, key]) => {
                globalThis.localStorage.setItem("ontheclock.league.v1", league);
                globalThis.localStorage.setItem("ontheclock.dashboard.v1", key);
            },
            [
                JSON.stringify({ leagueId: "1180208371531350016", username: "some_user" }),
                JSON.stringify({ token: TOKEN }),
            ],
        );
        const page = await context.newPage();
        await page.route("**/api/**", (route) => json(route, {}, 404));
        await page.route("**/auth/me", (route) => json(route, { google: false, signedIn: false }));
        await page.goto(new URL(url, from).href);
        if (name === "Draft") await page.getByLabel("Draft link or number").waitFor();
        else await page.getByRole("button", { name, pressed: true }).waitFor();
        check(true, `the menu's "${name}" opens its page`);
        await context.close();
    }
    console.log("e2e: phone app ok");
} finally {
    await browser.close();
    server.close();
    server.closeAllConnections();
    folders.close();
    clearTimeout(watchdog);
}

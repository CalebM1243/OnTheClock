// The dashboard's pages with real-looking data on them, in a real Chromium: every League
// tab (with a made-up 12-team season, and again with the values charts find hardest),
// the keeper page with a plan, a practice draft under way, and the stats and strategies
// pages with the data the server serves. Each on a desktop, a phone and the smallest
// common phone (360 px), checked as in a11y.e2e.mjs: WCAG 2.1 AA with axe-core, target
// sizes, the page fitting the screen's width, and no chart label drawn over another or
// cut off.
//
// The screens are listed in league-screens/, one file per page. What the pages do beyond
// being fit to read is checked in league-behaviour.e2e.mjs.
//
//   npm run build:dashboard && node tests/e2e/league-pages.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a full-page screenshot of every screen there. Nothing
// reaches the internet: the build is served from 127.0.0.1 and every API call and photo
// is answered by the test. Every wait has a limit, and the whole run is stopped after
// eight minutes.
import { existsSync, mkdirSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "playwright-core";

import {
    CALM,
    DESKTOP,
    PHONE,
    SMALL_PHONE,
    WAIT,
    check,
    pageProblems,
    serve,
    lanes,
} from "./audit.mjs";
import { answerAll, rememberFirst } from "./league-answers.mjs";
import { wideButtons } from "./wide-buttons.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const DEVICES = [
    ["desktop", DESKTOP],
    ["phone", PHONE],
    ["360px", SMALL_PHONE],
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after eight minutes, giving up");
    process.exit(2);
}, 480_000);

/** Table headings with a word split over two lines, as a squeezed column does. */
function brokenHeadings(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll("th")].flatMap((cell) =>
            [...cell.childNodes]
                .filter((node) => node.nodeType === 3)
                .flatMap((node) =>
                    [...node.textContent.matchAll(/[A-Za-z]+/g)].filter((word) => {
                        const range = document.createRange();
                        range.setStart(node, word.index);
                        range.setEnd(node, word.index + word[0].length);
                        return range.getClientRects().length > 1;
                    }),
                )
                .map((word) => `layout: the heading word "${word[0]}" is split over lines`),
        ),
    );
}

/** Players without a picture whose circle has their club's color: they would look like one
 * of the league's teams. */
function clubDiscs(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll(".op-disc")]
            .filter((disc) => disc.querySelector("img") === null)
            .filter((disc) => {
                const probe = document.createElement("i");
                probe.style.background = "var(--team)";
                disc.append(probe);
                const club = globalThis.getComputedStyle(probe).backgroundColor;
                probe.remove();
                const own = globalThis.getComputedStyle(disc).backgroundColor;
                return club !== "rgba(0, 0, 0, 0)" && own === club;
            })
            .map((disc) => `the circle "${disc.textContent}" has a club's color`)
            .slice(0, 5),
    );
}

/** Every other screen: the audits are nearly all of this file's time (313 of 341 s here), so
 * league-pages-2.e2e.mjs takes the screens in between, as a file of its own in another job. A new screen lands in one half or the other by itself. */
const HALF = Number(process.env.OTC_LEAGUE_HALF ?? 0);

/** How many screens are audited at once. */
const LANES = 3;

/** Every screen, from league-screens/: one file per page, so a new page adds its own file
 * and changes no other. A file with no screen, or two screens with one name, fails here, so
 * there are never fewer screens than files. */
async function screens() {
    const folder = join(root, "tests/e2e/league-screens");
    const names = new Set();
    const list = [];
    const files = readdirSync(folder)
        .filter((name) => name.endsWith(".mjs"))
        .sort();
    check(files.length > 0, "there are screen files");
    for (const file of files) {
        const mine = (await import(pathToFileURL(join(folder, file)).href)).default();
        if (mine.length === 0) throw new Error(`league-screens/${file} has no screen`);
        for (const screen of mine) {
            if (names.has(screen.name)) throw new Error(`two screens are named ${screen.name}`);
            names.add(screen.name);
            list.push(screen);
        }
    }
    return list;
}

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    // OTC_COLOR_SCHEME=light runs every check with a light device (the default is dark).
    const colorScheme = process.env.OTC_COLOR_SCHEME === "light" ? "light" : "dark";
    const openPage = browser.newPage.bind(browser);
    browser.newPage = (options = {}) => openPage({ colorScheme, ...CALM, ...options });
    try {
        const problems = [];
        let count = 0;
        // LANES screens at a time: most of each is waiting for the page to settle. What
        // they find is read in the screens' order.
        const lane = lanes(LANES);
        const audit = async (screen, device, settings) => {
            const lines = [];
            const page = await browser.newPage(settings);
            page.setDefaultTimeout(WAIT);
            const errors = [];
            page.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
            try {
                await answerAll(
                    page,
                    screen.extremes,
                    screen.guillotine,
                    screen.fine,
                    screen.state ?? null,
                );
                await rememberFirst(page);
                await page.goto(`${base}${screen.path}`);
                await screen.act(page);
                await page.waitForTimeout(200);
                lines.push(
                    ...errors,
                    ...(await pageProblems(page, null, settings)),
                    ...(await brokenHeadings(page)),
                    ...(await clubDiscs(page)),
                    ...(screen.verify ? await screen.verify(page, settings) : []),
                );
                // Last: it widens the window.
                if (device === "desktop") lines.push(...(await wideButtons(page)));
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `${screen.name}-${device}.png`),
                        fullPage: true,
                    });
            } catch (error) {
                lines.push(error.message.split("\n")[0]);
            } finally {
                await page.close();
            }
            return lines.map((line) => `${screen.name} ${device}: ${line}`);
        };
        const audits = [];
        const all = await screens();
        console.log(`${all.length} screens, each on ${DEVICES.length} devices`);
        for (const screen of all.filter((_, at) => at % 2 === HALF))
            for (const [device, settings] of DEVICES)
                audits.push(lane(() => audit(screen, device, settings)));
        for (const lines of await Promise.all(audits)) {
            problems.push(...lines);
            count += 1;
        }
        check(
            problems.length === 0,
            `${count} screens with data pass WCAG 2.1 AA, the target sizes, the screen's width and the chart labels${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });

// "Your bench against the free players" (#3153) in a real Chromium, on the Waivers tab: a
// laptop, a phone and the narrowest phone, dark and light. The bench stands under the free
// players, takes the roster card's place, and follows the list's switch.
//
//   npm run build:dashboard && node tests/e2e/your-bench.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of the card.
import { mkdirSync, mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { freePlayers, waiverAdvice } from "./league-fixture.mjs";
import { answerAll, rememberFirst } from "./league-answers.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const NARROW = { ...SMALL_PHONE, viewport: { width: 320, height: 640 } };

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-bench-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

/** The free list's answer with your roster and the best free player at each position. */
function withBench() {
    const answer = freePlayers(null);
    const side = (player, i, extra = {}) => ({
        player,
        ahead: 3 * player.projected - (i % 4) * 2,
        state: "unknown",
        reserve: false,
        ...extra,
    });
    return {
        ...answer,
        mine: waiverAdvice().roster.map((p, i) => side(p, i, i === 14 ? { reserve: true } : {})),
        best: answer.players.map((row, i) => side(row.player, i)),
    };
}

async function walk(page, settings, shot) {
    const card = page.getByRole("region", { name: "Your bench against the free players" });
    await card.getByText("Points expected over the next 3 weeks").waitFor();
    const problems = [];
    if ((await page.locator("#otl-roster-title").count()) > 0)
        problems.push("the roster card is still there");
    await page
        .getByRole("group", { name: "Points" })
        .getByRole("button", { name: "This week", exact: true })
        .click();
    await card.getByText("Points expected this week").waitFor();
    await card.scrollIntoViewIfNeeded();
    await shot();
    problems.push(...(await pageProblems(page, null, settings)));
    return problems;
}

async function run(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    const shot = async () => {
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `bench-${device}-${scheme}.png`) });
    };
    try {
        await answerAll(page, false);
        await page.route("**/api/v1/sleeper/leagues/*/free*", (route) =>
            route.fulfill({ contentType: "application/json", body: JSON.stringify(withBench()) }),
        );
        await rememberFirst(page);
        await page.goto(`${base}/app/league/#waivers`);
        problems.push(...(await walk(page, settings, shot)));
    } catch (error) {
        problems.push(error.message.split("\n").slice(0, 4).join(" | "));
    } finally {
        await context.close();
    }
    return problems.map((line) => `${device} ${scheme}: ${line}`);
}

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const [device, settings] of [
            ["1440px", { ...DESKTOP, viewport: { width: 1440, height: 900 } }],
            ["390px", { ...PHONE, viewport: { width: 390, height: 844 } }],
            ["320px", NARROW],
        ])
            for (const scheme of ["dark", "light"])
                problems.push(...(await run(browser, base, device, settings, scheme)));
        check(
            problems.length === 0,
            `your bench stands beside the free players${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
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

// A trade carried to Dynasty values in the address (#3200), with made-up players: both sides
// filled, checked once, the way back, and the page's one name.
//
//   npm run build:dashboard && node tests/e2e/dynasty-carry.e2e.mjs [screenshot-dir]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";
import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";

const dashboard = join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard");
const shots = process.argv[2];

const NAMES = ["Eli Marsh", "Devon Pryce", "Aiden Cross", "Marcus Dell", "Tyrell Hobbs"];
const VALUES = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "made up",
    players: NAMES.map((name, i) => ({
        playerId: String(i + 1),
        name,
        position: ["WR", "RB", "QB", "TE", "WR"][i],
        team: "KC",
        place: i + 1,
        value: 300 - i * 40,
    })),
    picks: [],
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
};
const TRADE = {
    format: "1qb",
    sides: [
        { items: [], total: 560 },
        { items: [], total: 220 },
    ],
    favored: 0,
    lead: 0.6,
    rightShare: 0.8,
    unknown: [],
};

async function carried(browser, name, device, colorScheme, base) {
    const context = await contextWithStore(browser, { ...device, colorScheme });
    context.setDefaultTimeout(WAIT);
    const page = await context.newPage();
    let checks = 0;
    await page.route("**/api/**", (route) => route.fulfill({ status: 404, json: {} }));
    await page.route("**/api/v1/dynasty/**", (route) => {
        const posted = route.request().method() === "POST";
        if (posted) checks += 1;
        return route.fulfill({ json: posted ? TRADE : VALUES });
    });
    await page.goto(`${base}dynasty/?give=1.2&get=3#trade`);
    await page.locator(".otdy-headline").waitFor();
    check(checks === 1, `${name}: checked once by itself (${checks})`);
    check((await page.title()).startsWith("Dynasty values"), `${name}: the title is the name`);
    await page.getByRole("link", { name: "Back to this season's check" }).waitFor();
    await still(page);
    if (shots) await page.screenshot({ path: join(shots, `dynasty-${name}.png`), fullPage: true });
    const problems = await pageProblems(page, ".otdy-checker", device);
    check(problems.length === 0, `${name}: ${problems.join("; ") || "no problems"}`);
    await context.close();
}

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(dashboard);
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    const laptop = { viewport: { width: 1440, height: 900 } };
    const phone = { ...PHONE, viewport: { width: 390, height: 844 } };
    for (const [name, device, scheme] of [
        ["390-light", phone, "light"],
        ["390-dark", phone, "dark"],
        ["1440-light", laptop, "light"],
        ["1440-dark", laptop, "dark"],
    ]) {
        await carried(browser, name, device, scheme, base);
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}

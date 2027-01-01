// How the newest pages sit (27 Dec 2026's): what a look pass set right and a screenshot
// would be the only other way to notice.
//
//   npm run build:dashboard && node tests/e2e/newest-look.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped after
// two minutes.
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { json, remember } from "./league-answers.mjs";
import { answers, openTab } from "./screens.mjs";

const dist = fileURLToPath(new URL("../../dist/dashboard", import.meta.url));

const VALUES = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "made up",
    changeDays: 30,
    players: ["Marvin Harrison Jr.", "Jaxon Smith-Njigba", "Amon-Ra St. Brown"].map((name, i) => ({
        playerId: `p${i}`,
        name,
        position: "WR",
        team: "KC",
        place: i + 1,
        value: 900 - i * 100,
        change: { value: 40 - i, places: 12 - i },
    })),
    picks: [{ round: 1, slot: null, value: 100 }],
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
};

const NARROW = { ...PHONE, viewport: { width: 320, height: 640 } };

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const server = await serve(dist, "/app");
const base = `http://127.0.0.1:${server.address().port}/app`;
const browser = await launchBrowser();

async function on(settings, path, run) {
    const page = await browser.newPage({ ...settings, reducedMotion: "reduce" });
    page.setDefaultTimeout(WAIT);
    try {
        await answers(page);
        await page.route("**/api/v1/dynasty/**", (route) => json(route, VALUES));
        await page.goto(`${base}/${path}/`);
        if (path === "league") await remember(page);
        await run(page);
    } finally {
        await page.close();
    }
}

try {
    for (const settings of [PHONE, DESKTOP]) {
        await on(settings, "league", async (page) => {
            await openTab(page, "Waivers");
            const title = page.getByRole("heading", { name: "Best free players" });
            const [a, b] = await Promise.all([
                title.boundingBox(),
                page.getByRole("button", { name: "All players", exact: true }).boundingBox(),
            ]);
            const off = Math.abs(a.y + a.height / 2 - (b.y + b.height / 2));
            check(off <= 2, `"All players" is level with its title (${off} px off)`);
            check(b.height >= 40, `"All players" can be tapped (${b.height} px)`);
        });
    }
    await on(DESKTOP, "league", async (page) => {
        await openTab(page, "Power rankings");
        const rows = page.locator(".otl-str-rows > li");
        await rows.first().waitFor();
        const [first, second] = await Promise.all([
            rows.nth(0).boundingBox(),
            rows.nth(1).boundingBox(),
        ]);
        check(first.y === second.y, "a laptop shows two positions side by side");
    });
    for (const [settings, lines] of [
        [PHONE, "two lines"],
        [NARROW, "its name on a line of its own"],
    ]) {
        await on(settings, "dynasty", async (page) => {
            await page.getByRole("button", { name: "Movers", exact: true }).click();
            const row = page.locator(".otdy-movedrow").first();
            await row.waitFor();
            const [whole, name, value] = await Promise.all([
                row.boundingBox(),
                row.locator(".op-cell").boundingBox(),
                row.locator("strong").last().boundingBox(),
            ]);
            const beside = value.x >= name.x + name.width;
            const narrow = settings === NARROW;
            check(beside !== narrow, `a mover at ${settings.viewport.width} px: ${lines}`);
            if (!narrow) check(whole.height <= 80, `a mover's row is short (${whole.height} px)`);
            const wide = await page.evaluate(
                () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
            );
            check(wide <= 0, "the movers do not widen the page");
        });
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}

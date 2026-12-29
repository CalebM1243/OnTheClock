// An empty kicker spot on a Sunday (issue #3074): This week, Lineup and Waivers name the
// same free player and the same player to drop, on a phone and a laptop.
//
//   npm run build:dashboard && node tests/e2e/spot-move.e2e.mjs
//
// A made-up league; nothing reaches the internet. OTC_SHOTS=<folder> keeps pictures.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { freePlayers, lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

const LAPTOP = { viewport: { width: 1440, height: 900 } };
const WHO = "Hollis Birch";
const DROP = "Drop Teo Norwood: he is on a bye.";

const lineup = () => {
    const whole = lineupAdvice();
    const kicker = {
        ...whole.bench[0],
        playerId: "teo",
        name: "Teo Norwood",
        position: "K",
        projected: 0,
        meets: undefined,
    };
    const hole = { slot: "K", player: kicker, reason: "no game or no points projected" };
    return { ...whole, week: waiverAdvice().week, holes: [{ ...hole, onBye: true, fix: null }] };
};

const free = () => {
    const list = freePlayers();
    const row = list.players[0];
    const birch = {
        ...row,
        player: { ...row.player, playerId: "birch", name: WHO, position: "K" },
        addable: "now",
        gain: null,
        drop: null,
        state: "ahead",
        kickoff: "2026-12-20T21:25:00Z",
    };
    return { ...list, position: "K", inPlay: true, players: [birch] };
};

async function tab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("button", { name: label, exact: true }).first().click();
}

const root = fileURLToPath(new URL("../..", import.meta.url));
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
try {
    for (const [label, device] of [
        ["390 px", PHONE],
        ["1440 px", LAPTOP],
    ]) {
        for (const colorScheme of ["dark", "light"]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page, false);
            await page.route(/\/sleeper\/leagues\/\d+\/lineup($|\?)/, (route) =>
                json(route, lineup()),
            );
            await page.route(/\/free($|\?)/, (route) => json(route, free()));
            await page.goto(`${base}/app/league/`);
            await remember(page);
            for (const name of ["This week", "Lineup", "Waivers"]) {
                await tab(page, name);
                const row = page.locator(".otl-fix", { hasText: "Teo Norwood" }).first();
                await row.getByText(DROP).waitFor({ timeout: WAIT });
                await row.getByText(WHO).first().waitFor({ timeout: WAIT });
                check(true, `${label} ${colorScheme}: ${name} names ${WHO} and drops Teo Norwood`);
                if (process.env.OTC_SHOTS !== undefined) {
                    const slug = name.toLowerCase().replace(" ", "-");
                    const file = `${slug}-${label.split(" ")[0]}-${colorScheme}.png`;
                    await row.evaluate((el) => el.scrollIntoView({ block: "center" }));
                    await page.screenshot({ path: join(process.env.OTC_SHOTS, file) });
                }
            }
            await context.close();
        }
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}

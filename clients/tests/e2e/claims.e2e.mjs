// "My claims" (#3123) in a real Chromium, on the Waivers tab: a laptop, a phone and the
// narrowest phone, dark and light. Open the sheet, drag a line up, close it with Back.
//
//   npm run build:dashboard && node tests/e2e/claims.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of the sheet.
import { mkdirSync, mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { answerAll, rememberFirst } from "./league-answers.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const NARROW = { ...SMALL_PHONE, viewport: { width: 320, height: 640 } };

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-claims-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

async function walk(page, settings, shot) {
    await page.getByRole("button", { name: "My claims" }).click();
    const sheet = page.getByRole("dialog", { name: "My claims" });
    await sheet.getByRole("heading", { name: "My claims" }).waitFor();
    const names = () => sheet.locator(".otl-claim .op-name").allInnerTexts();
    const before = await names();
    if (before.length < 2) return ["the sheet didn't start with the suggested claims"];
    await page.waitForTimeout(600); // the sheet slides in
    const handle = sheet.locator(".otl-claim-handle").nth(1);
    const to = await sheet.locator(".otl-claim").first().boundingBox();
    const from = await handle.boundingBox();
    await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
    await page.mouse.down();
    await page.mouse.move(from.x + from.width / 2, to.y + 2, { steps: 4 });
    await page.mouse.up();
    const after = await names();
    const problems =
        after[0] === before[1] ? [] : [`dragging didn't move a line: ${after.join(", ")}`];
    await shot();
    problems.push(...(await pageProblems(page, null, settings)));
    const wide = await sheet.evaluate((d) => d.scrollWidth - d.clientWidth);
    if (wide > 0) problems.push(`the sheet scrolls sideways by ${wide}px`);
    await page.goBack();
    await sheet.waitFor({ state: "detached" });
    return problems;
}

/** A name typed in the sheet: what it finds is a list of rows, as wide as the sheet. The
 * search is another page's, whose styles this one has to bring. */
async function finding(page, shot) {
    await page.route("**/api/v1/keepers/players?**", (route) =>
        route.fulfill({
            contentType: "application/json",
            body: JSON.stringify([
                { playerId: "900", name: "Riley Brooks-Vandenberg", position: "RB", team: "KC" },
            ]),
        }),
    );
    await page.getByRole("button", { name: "My claims", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "My claims" });
    await sheet.getByLabel("Find a player").fill("Riley");
    const row = sheet.locator(".otk-found button");
    await row.waitFor();
    await row.scrollIntoViewIfNeeded();
    await shot("found");
    const look = await row.evaluate((button) => ({
        bullets: globalThis.getComputedStyle(button.closest("ul")).listStyleType,
        short: button.closest("ul").clientWidth - button.offsetWidth,
    }));
    await page.goBack();
    await sheet.waitFor({ state: "detached" });
    return look.bullets === "none" && look.short <= 1
        ? []
        : [`the names found are unstyled: ${look.bullets}, ${look.short}px short of the row`];
}

/** A free player's row, opened: its button puts him in the list. */
async function fromFree(page, shot) {
    const add = page.getByRole("button", { name: /^Add to my claims/ });
    const rows = page.locator(".otl-free .otl-slim-open");
    await rows.first().waitFor();
    for (let i = 0; i < (await rows.count()) && (await add.count()) === 0; i++)
        await rows.nth(i).click();
    if ((await add.count()) === 0) return ["no free player could be added to the list"];
    await add.scrollIntoViewIfNeeded();
    await shot("free");
    const name = (await add.innerText()) && (await add.locator(".ot-sr").textContent());
    await add.click();
    await page.getByText("In My claims.").waitFor();
    await page.getByRole("button", { name: "My claims", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "My claims" });
    await sheet.locator(".otl-claim .op-name").first().waitFor();
    const listed = await sheet.locator(".otl-claim .op-name").allInnerTexts();
    await page.goBack();
    await sheet.waitFor({ state: "detached" });
    const wanted = name.replace(/^: /, "").trim();
    return listed.some((one) => one.includes(wanted)) ? [] : [`${wanted} isn't in the sheet`];
}

async function run(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    const shot = async (what = "claims") => {
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `${what}-${device}-${scheme}.png`) });
    };
    try {
        await answerAll(page, false);
        await rememberFirst(page);
        await page.goto(`${base}/app/league/#waivers`);
        problems.push(...(await walk(page, settings, shot)));
        problems.push(...(await finding(page, shot)));
        problems.push(...(await fromFree(page, shot)));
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
            `the claim list opens, reorders and closes${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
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

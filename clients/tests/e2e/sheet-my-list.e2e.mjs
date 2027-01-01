// The cheat sheet with "My list" (#2538), on a made-up full sheet (12 teams, 16 rounds): the
// list fits a 320 px phone, passes the accessibility checks in both colors, and with 15 listed
// players the sheet still prints on the one page it takes without them.
//
//   npm run build:dashboard && node tests/e2e/sheet-my-list.e2e.mjs [screenshot-dir]
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";
import { playerView } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const made = JSON.parse(readFileSync(join(root, "tests/fixtures/sheet-12x16.json"), "utf8"));
const SHEET = JSON.stringify({
    snapshot: {
        version: 1,
        picksMade: 0,
        context: {
            season: "2027",
            settings: { teams: 12, rounds: 16, draftType: "snake", reversalRound: 0 },
            slotToManagerId: Object.fromEntries(
                Array.from({ length: 12 }, (_, i) => [i + 1, `m${i + 1}`]),
            ),
            tradedPicks: [],
            managers: [],
            roster: {
                slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 7 },
                positionLimits: {},
            },
        },
    },
    advice: {
        advice: { auction: null, advice: { options: [] } },
        projections: { readAt: "2027-08-20T12:00:00Z", standsInFor: null },
    },
    availability: made.availability,
    noOddsBecause: null,
    board: made.board,
});

/** Every tenth player of the board, a long note on some. */
const listOf = (count) =>
    made.board
        .filter((_, i) => i % 10 === 0)
        .slice(0, count)
        .map((p, i) => ({
            playerId: p.playerId,
            tag: "target",
            note: i % 3 === 0 ? "Wait for him, he slides in every practice draft I run" : "",
        }));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });

/** The sheet on the screen for a person with `count` players listed. */
async function open(count, device) {
    const context = await contextWithStore(browser, device);
    context.setDefaultTimeout(WAIT);
    await context.addInitScript(() => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
    });
    const page = await context.newPage();
    const json = (body) => (route) => route.fulfill({ contentType: "application/json", body });
    await page.route("**/api/v1/sheet?*", json(SHEET));
    await page.route("**/api/v1/board/notes", json(JSON.stringify(listOf(count))));
    await page.route("**/api/v1/board/notes/order", json(JSON.stringify({ players: [] })));
    const read = page.waitForResponse("**/api/v1/board/notes");
    await page.goto(`${base}cheatsheet/`);
    await read;
    await page.getByRole("button", { name: "Make my sheet" }).click();
    await page.locator(".cs-sheet").waitFor();
    if (count > 0)
        await page
            .locator(".cs-mine li")
            .nth(count - 1)
            .waitFor();
    return { context, page };
}

async function pagesPrinted(count) {
    const { context, page } = await open(count, { viewport: { width: 1200, height: 900 } });
    const pdf = await page.pdf({ preferCSSPageSize: true });
    if (shots) {
        await page.emulateMedia({ media: "print" });
        await page.setViewportSize({ width: 740, height: 1000 });
        await page.screenshot({ path: join(shots, `list-print-${count}.png`), fullPage: true });
    }
    await context.close();
    return pdf.toString("latin1").match(/\/Type\s*\/Page\b/g)?.length ?? 0;
}

/** A name of each kind on the sheet opens his view, asked for by the bare id (#2598). */
async function namesOpen() {
    const { context, page } = await open(15, { ...PHONE, viewport: { width: 390, height: 700 } });
    const asked = [];
    await page.route("**/api/v1/players/**", (route) => {
        const id = decodeURIComponent(new URL(route.request().url()).pathname.split("/").pop());
        asked.push(id);
        return route.fulfill({ json: { ...playerView(), playerId: id } });
    });
    for (const [kind, within] of [
        ["a tier", ".cs-grid"],
        ["the picks table", ".cs-windows"],
        ["my list", ".cs-mine"],
    ]) {
        const name = page.locator(`${within} .ot-tapname`).first();
        const { height } = await name.boundingBox();
        check(height >= 24, `${kind}: a name is ${Math.round(height)} px to touch`);
        await name.click();
        await page.locator("dialog.otv[open]").getByText("Ankle").first().waitFor();
        await page.keyboard.press("Escape");
        await page.locator("dialog.otv[open]").waitFor({ state: "detached" });
    }
    check(asked.length > 0 && asked.every((id) => !id.includes(":")), `bare ids: ${asked}`);
    await context.close();
}

/** In the picks table a comma stays on the line of the name before it. */
async function commasStay() {
    const device = { ...PHONE, viewport: { width: 320, height: 700 } };
    const { context, page } = await open(15, device);
    await still(page);
    const { commas, alone } = await page.locator(".cs-windows").evaluate((table) => {
        const { document, NodeFilter } = globalThis;
        const texts = document.createTreeWalker(table, NodeFilter.SHOW_TEXT);
        const middle = (box) => (box.top + box.bottom) / 2;
        let commas = 0;
        let alone = 0;
        for (let text = texts.nextNode(); text !== null; text = texts.nextNode()) {
            if (text.textContent !== ", ") continue;
            let name = text.previousSibling;
            while (name !== null && !name.classList?.contains("ot-tapname"))
                name = name.previousSibling;
            if (name === null) continue;
            const comma = document.createRange();
            comma.setStart(text, 0);
            comma.setEnd(text, 1);
            const last = [...name.getClientRects()].at(-1);
            commas += 1;
            if (Math.abs(middle(comma.getBoundingClientRect()) - middle(last)) > 8) alone += 1;
        }
        return { commas, alone };
    });
    check(commas > 0 && alone === 0, `commas on a line of their own: ${alone} of ${commas}`);
    await context.close();
}

try {
    for (const [name, width, colorScheme] of [
        ["small", 320, "dark"],
        ["phone", 390, "light"],
        ["desktop", 1200, "dark"],
    ]) {
        const device =
            width > 800
                ? { viewport: { width, height: 900 } }
                : { ...PHONE, viewport: { width, height: 700 } };
        const { context, page } = await open(15, { ...device, colorScheme });
        await still(page);
        const problems = await pageProblems(page, ".cs-mine", device);
        check(problems.length === 0, `${name}: ${problems.join("; ") || "no problems"}`);
        const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
        check(wide <= width, `${name}: nothing runs off a ${width} px screen (${wide})`);
        if (shots) await page.screenshot({ path: join(shots, `list-${name}.png`), fullPage: true });
        if (width === 390) {
            const top = async (label) =>
                (await page.getByRole("button", { name: label }).boundingBox()).y;
            const save = await top("Save as a spreadsheet");
            check(save === (await top("Change settings")), `${name}: two buttons share a row`);
        }
        await context.close();
    }
    await namesOpen();
    await commasStay();
    const without = await pagesPrinted(0);
    const listed = await pagesPrinted(15);
    check(without === 1 && listed === 1, `one page without and with 15 (${without}, ${listed})`);
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}

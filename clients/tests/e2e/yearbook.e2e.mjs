// The yearbook (/app/yearbook/) in a real Chromium, and as printed: a PDF on letter paper
// with the installed browser, its pages counted, and its rows kept whole.
//
//   npm run build:dashboard && node tests/e2e/yearbook.e2e.mjs
//
// OTC_SHOTS=<folder> also saves screenshots and the PDF there. Nothing reaches the
// internet; every wait has a limit and the run is stopped after three minutes.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { playoffOddsOver } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

async function open(browser, base, settings) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    await answerAll(page, false);
    await page.goto(`${base}/yearbook/`);
    await remember(page);
    await page.locator("button:has-text('Print or save as PDF'):enabled").waitFor();
    return page;
}

/** How far the middle of each part of the cover is from the middle of the cover. */
const offCenter = (page) =>
    page.evaluate(() => {
        const middle = (box) => (box.left + box.right) / 2;
        const cover = document.querySelector(".oty-cover");
        const at = middle(cover.getBoundingClientRect());
        // The words themselves: a paragraph can be narrower than the cover, and to one side.
        const shown = [...cover.children].filter((part) => part.getBoundingClientRect().width > 0);
        const words = shown.map((part) => {
            const range = document.createRange();
            range.selectNodeContents(part);
            const box = range.getBoundingClientRect();
            return Math.abs(middle(box.width > 0 ? box : part.getBoundingClientRect()) - at);
        });
        return words.length < 4 ? Infinity : Math.max(...words);
    });

/** The Season recap of a finished league: one Share, level with the title, the way to every
 * other page of the season, and the way back from each (issue #3178). */
async function recap(browser, base, name, settings) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    await answerAll(page, false);
    await page.route("**/playoff-odds*", (route) => json(route, playoffOddsOver()));
    await page.goto(`${base}/yearbook/`);
    await remember(page);
    await page.locator(".oty-cover strong").waitFor();
    const cover = await offCenter(page);
    check(cover <= 1, `${name}: the cover is centered as a whole (${cover} px off)`);
    await page.emulateMedia({ media: "print" });
    const printed = await offCenter(page);
    check(printed <= 1, `${name}: and on paper (${printed} px off)`);
    await page.emulateMedia({ media: null });

    await page.goto(`${base}/league/#recap`);
    const more = page.getByRole("region", { name: "More of this season" });
    await more.waitFor();
    const wide = await page.evaluate(
        () => document.documentElement.scrollWidth - globalThis.innerWidth,
    );
    check(wide <= 0, `${name}: the finished recap fits the screen's width`);
    const [title, share] = await Promise.all([
        page.locator("#otr-title").boundingBox(),
        page.getByRole("button", { name: "Share", exact: true }).boundingBox(),
    ]);
    const off = Math.abs(title.y + title.height / 2 - (share.y + share.height / 2));
    check(off <= 2 && share.x > title.x + title.width, `${name}: Share is top right (${off} px)`);
    if (SHOTS !== null)
        await page.screenshot({
            path: join(SHOTS, `recap-${name}-${settings.colorScheme}.png`),
            fullPage: true,
        });
    await more.getByRole("button", { name: /Left on your bench/ }).click();
    await page.getByRole("button", { name: /^Back to Season recap/ }).click();
    await more.getByRole("link", { name: /yearbook/ }).click();
    await page.locator(".oty-cover strong").waitFor();
    await page.getByRole("link", { name: "Back to Season recap" }).click();
    await more.waitFor();
    check(true, `${name}: both ways back lead to the recap`);
    await page.close();
}

/** Pages in a PDF: each is an object of type Page. */
const pagesIn = (pdf) => pdf.toString("latin1").match(/\/Type\s*\/Page\b/g)?.length ?? 0;

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"), "/app");
    const base = `http://127.0.0.1:${server.address().port}/app`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        for (const [name, device] of [
            ["laptop", DESKTOP],
            ["phone", PHONE],
        ]) {
            for (const colorScheme of ["dark", "light"]) {
                await recap(browser, base, name, { ...device, colorScheme });
                const page = await open(browser, base, { ...device, colorScheme });
                const wide = await page.evaluate(
                    () => document.documentElement.scrollWidth - globalThis.innerWidth,
                );
                check(wide <= 0, `${name} ${colorScheme}: the book fits the screen's width`);
                // Only a table that says it scrolls may be wider than its card.
                const cut = await page.evaluate(
                    () =>
                        [...document.querySelectorAll(".oty-part table:not(.otrb-grid)")].filter(
                            (t) =>
                                !t.closest(".oty-scroll") &&
                                t.getBoundingClientRect().right >
                                    t.closest("section").getBoundingClientRect().right,
                        ).length,
                );
                check(cut === 0, `${name} ${colorScheme}: every table stays in its card (${cut})`);
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `yearbook-${name}-${colorScheme}.png`),
                        fullPage: true,
                    });
                await page.close();
            }
        }
        // On the narrowest phone a row's record and points share a line: neither is left alone.
        const small = await open(browser, base, {
            ...PHONE,
            viewport: { width: 320, height: 640 },
        });
        const apart = await small.evaluate(
            () =>
                [...document.querySelectorAll(".oty-stack tbody tr")].filter((row) => {
                    const [, ...numbers] = row.children;
                    const tops = numbers.map((n) => Math.round(n.getBoundingClientRect().top));
                    return Math.max(...tops) - Math.min(...tops) > 4;
                }).length,
        );
        check(apart === 0, `320 px: the numbers of a team share a line (${apart} rows apart)`);
        await small.close();
        const page = await open(browser, base, { ...DESKTOP, colorScheme: "dark" });
        const parts = await page.locator(".oty-part").count();
        check(parts >= 5, `the book has its parts (${parts})`);
        await page.emulateMedia({ media: "print", colorScheme: "dark" });
        const paper = await page.evaluate(() => {
            const style = (selector) => {
                const found = document.querySelector(selector);
                return found === null ? null : globalThis.getComputedStyle(found);
            };
            return {
                ground: style("body")?.backgroundColor,
                row: style(".oty-part tbody tr")?.breakInside,
                team: style(".oty-team-card")?.breakInside,
                cut: [...document.querySelectorAll(".oty-part, .oty-scroll, .otrb-box")].filter(
                    (e) => e.scrollWidth > e.clientWidth + 1,
                ).length,
            };
        });
        check(paper.ground === "rgb(255, 255, 255)", `printed on white (${paper.ground})`);
        check(paper.row === "avoid" && paper.team === "avoid", "no row or team is cut in two");
        check(paper.cut === 0, `nothing runs off the side of the paper (${paper.cut})`);
        const pdf = await page.pdf({ format: "Letter", printBackground: true });
        const sheets = pagesIn(pdf);
        check(sheets >= 3 && sheets <= parts + 12, `it prints on ${sheets} sheets`);
        if (SHOTS !== null) writeFileSync(join(SHOTS, "yearbook.pdf"), pdf);
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();

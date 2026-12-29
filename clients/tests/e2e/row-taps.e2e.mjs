// A tap on a row opens that row. A picture's touch area (`Tap`, `TeamTap`, player/Tap.tsx)
// is stretched over its nearest positioned ancestor: a row without `ot-taps` hands it the
// whole page, and then every tap opens the last one. All-league and Awards shipped that way.
//
// On every screen of screens.mjs and every page of the League page's More list (so a new one
// is looked at without a line here):
// 1. no stretched touch area covers someone else's button;
// 2. the first, middle and last button and name, clicked with the mouse, open their own.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/row-taps.e2e.mjs
//
// This file looks on a laptop, row-taps-phone.e2e.mjs on a phone.
//
// Nothing reaches the internet. Every wait has a limit and the run stops after five minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, DESKTOP, PHONE, WAIT, check, drawn, lanes, serve } from "./audit.mjs";
import { rememberFirst } from "./league-answers.mjs";
import { SCREENS, answers, openScreen, openTab } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after five minutes, giving up");
    process.exit(2);
}, 300_000);
/** Which screen size this run looks at: row-taps-phone.e2e.mjs has the phone. In one file they
 * took up to 236 of the 240 s a file may take on CI (12-29). */
const DEVICE = process.env.OTC_TAPS_ON === "phone" ? PHONE : DESKTOP;
const OPENERS = ".ot-tap, .ot-tapname";

async function settled(page) {
    await drawn(page);
    await page.evaluate(() => {
        for (const fade of document.getAnimations())
            if (fade.effect?.getComputedTiming().endTime < 5_000) fade.finish();
    });
}

/** 1, run in the page. */
function coveringProblems() {
    const whose = (button) => button.dataset.player ?? button.dataset.team;
    return [...document.querySelectorAll('.ot-tap[data-alone="false"]')]
        .filter((button) => button.checkVisibility())
        .flatMap((button) => {
            const box = button.offsetParent ?? document.body;
            const other = [...box.querySelectorAll(".ot-tap")].find(
                (one) => whose(one) !== whose(button) && one.checkVisibility(),
            );
            return other === undefined
                ? []
                : [
                      `"${button.ariaLabel}" covers "${other.ariaLabel}" (.${box.className || box.tagName}: does the row have ot-taps?)`,
                  ];
        })
        .slice(0, 3);
}

/** 2: what is clicked, and whether what opened says it. Returns how many were clicked. */
async function click(page, found) {
    const all = page.locator(`:is(${OPENERS}):visible`);
    const count = await all.count();
    const picks = count === 0 ? [] : [...new Set([0, Math.floor(count / 2), count - 1])];
    let clicked = 0;
    for (const i of picks) {
        const one = all.nth(i);
        const said = (await one.getAttribute("aria-label")) ?? (await one.textContent());
        const name = said.replace(/, (player|team) details$/, "").trim();
        try {
            await one.click({ timeout: 5_000 });
            const sheet = page.locator("dialog[open]").last();
            await sheet.waitFor({ timeout: 8_000 });
            // A sentence may call him by his last name, so the words are looked for.
            await sheet
                .getByRole("heading", { name: new RegExp(name.split(" ").at(-1), "i") })
                .first()
                .waitFor({ timeout: 8_000 });
            clicked += 1;
            await page.keyboard.press("Escape");
            await page.locator("dialog[open]").waitFor({ state: "detached", timeout: 8_000 });
        } catch (error) {
            found.push(`"${name}" did not open: ${error.message.split("\n")[0]}`);
            return clicked;
        }
    }
    return clicked;
}

async function look(browser, bases, screen, device) {
    const where = `${screen.name} (${device === PHONE ? "phone" : "desktop"})`;
    const started = Date.now();
    const page = await browser.newPage({ ...device, ...CALM });
    page.setDefaultTimeout(WAIT);
    const found = [];
    let clicked = 0;
    try {
        await openScreen(page, bases, screen);
        await settled(page);
        found.push(...(await page.evaluate(coveringProblems)));
        // An open sheet covers the page: its own buttons were looked at just above.
        if ((await page.locator("dialog[open]").count()) === 0) clicked = await click(page, found);
    } catch (error) {
        found.push(`could not be looked at: ${error.message.split("\n")[0]}`);
    } finally {
        await page.close();
    }
    if (process.env.OTC_TRACE) console.log(where, Date.now() - started, clicked, found.join(" | "));
    return { clicked, found: found.map((line) => `${where}: ${line}`) };
}

/** Every page the League page offers, read off its bar and its More list. */
async function leaguePages(browser, base) {
    const page = await browser.newPage(DESKTOP);
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await rememberFirst(page);
    await page.goto(`${base}/app/league/`);
    const bar = page.getByRole("group", { name: "Section" });
    const direct = (await bar.getByRole("button").allTextContents()).map((words) => words.trim());
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.locator(".otl-menu li button").first().waitFor();
    const more = await page
        .locator(".otl-menu li button")
        .evaluateAll((buttons) => buttons.map((button) => button.ariaLabel));
    await page.close();
    return [...direct.filter((label) => label !== "More"), ...more].map((label) => ({
        name: `League page, ${label}`,
        path: "/app/league/",
        saved: true,
        act: (opened) => openTab(opened, label),
    }));
}

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"), "/app");
    const bases = {
        demo: `http://127.0.0.1:${demo.address().port}`,
        dashboard: `http://127.0.0.1:${dashboard.address().port}`,
    };
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const screens = [
            ...(await leaguePages(browser, bases.dashboard)),
            // screens.mjs has some of the League tabs too: they are in the list above.
            ...SCREENS.filter((screen) => !screen.name.startsWith("League, ")),
        ];
        const lane = lanes(4);
        const looked = await Promise.all(
            screens.map((screen) => lane(() => look(browser, bases, screen, DEVICE))),
        );
        const problems = looked.flatMap((one) => one.found);
        const clicked = looked.reduce((sum, one) => sum + one.clicked, 0);
        check(
            problems.length === 0,
            `${clicked} taps on ${screens.length} screens open their own${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
        // A run whose fixtures show nothing to tap would pass without having looked.
        check(clicked >= 50, `at least 50 taps were made (${clicked})`);
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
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

// "Keep on top" on the live Draft page, in Chromium's own small window: the draft moves into
// it as it stands (same tab, same team, same connection), drawn as on a phone and in the page's
// colors; a new board and the person's turn arrive there. It comes back by its button, by the page's button and by closing the window, and after a reload
// the button is offered again. Dark and light, one after the other: a browser has one such
// window at a time. (That the hidden page's clock stays right can't be seen here: Playwright
// keeps every page awake.)
//
//   npm run build:dashboard && node tests/e2e/keep-on-top.e2e.mjs
//
// Nothing reaches the internet.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { CALM, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const TEAM = 1;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

/** The recorded board after one pick, with the team in column `slot` on the clock. */
function boardFor(slot) {
    const message = JSON.parse(JSON.stringify(recorded.filter((one) => one.type === "live").at(1)));
    const { snapshot } = message;
    const managerId = snapshot.context.slotToManagerId[String(slot)];
    Object.assign(snapshot.onTheClock, { managerId, originalManagerId: managerId, slot });
    return JSON.stringify(message);
}

/** What the small window shows; null when there is none. */
const inSmall = (page) =>
    page.evaluate(() => {
        const small = globalThis.documentPictureInPicture.window;
        if (small === null) return null;
        const { document: doc } = small;
        const panel = doc.querySelector("#app > .otc");
        return {
            wide: small.innerWidth,
            over: doc.documentElement.scrollWidth - small.innerWidth,
            rails: panel?.dataset.rails,
            tab: doc.querySelector('[role="tab"][aria-selected="true"]')?.textContent,
            clock: doc.querySelector(".otc-clock-head")?.textContent,
            color: panel && small.getComputedStyle(panel).backgroundColor,
            focus: doc.activeElement?.textContent,
        };
    });

const inPage = (page) =>
    page.evaluate(() => {
        const panel = document.querySelector("#app > .otc");
        return {
            tab: document.querySelector('[role="tab"][aria-selected="true"]')?.textContent,
            color: panel && globalThis.getComputedStyle(panel).backgroundColor,
            focus: document.activeElement?.textContent,
            small: globalThis.documentPictureInPicture.window !== null,
        };
    });

/** Presses "Keep on top" and answers with the small window. */
async function moveOut(page) {
    const opened = page.context().waitForEvent("page");
    await page.getByRole("button", { name: "Keep on top" }).click();
    const small = await opened;
    small.setDefaultTimeout(WAIT);
    await page.getByRole("heading", { name: "Your draft is in the small window" }).waitFor();
    return small;
}

async function tour(browser, base, scheme) {
    const context = await browser.newContext({ ...CALM, viewport: null, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const expect = (ok, words) => void (ok || problems.push(words));
    page.on("pageerror", (error) => problems.push(error.message));
    const sockets = [];
    await context.route(/sleepercdn|espncdn/, (route) => route.abort());
    await context.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    await context.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
    await context.routeWebSocket(/\/channel$/, (ws) => {
        sockets.push(ws);
        ws.onMessage((text) => {
            if (text.includes('"token"')) ws.send(boardFor(2));
        });
    });
    await page.addInitScript((slot) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: slot } }),
        );
    }, TEAM);
    try {
        await page.goto(`${base}/?draft=900001`);
        await page.getByRole("tab", { name: "Board" }).click();
        const before = await inPage(page);

        let small = await moveOut(page);
        const out = await inSmall(page);
        expect(out.wide <= 400, `the small window is ${out.wide} px wide`);
        expect(out.over <= 0, `it runs ${out.over} px over`);
        expect(out.rails === "none", `it draws a computer's columns (${out.rails})`);
        expect(out.tab === "Board", `it opened on the tab "${out.tab}"`);
        expect(out.color === before.color, `its color is ${out.color}, not ${before.color}`);
        expect(out.focus === "Bring it back", `focus is on "${out.focus}"`);

        // The person's turn arrives there, and the tabs answer.
        sockets[0].send(boardFor(TEAM));
        await small.getByText("You're on the clock").first().waitFor();
        sockets[0].send(boardFor(2));
        await small.getByText("You're on the clock").first().waitFor({ state: "detached" });
        await small.getByRole("button", { name: /^My team/ }).click();
        await small.locator(".otc-sheet").waitFor();
        await small.getByRole("button", { name: /^My team/ }).click();
        await small.locator(".otc-sheet").waitFor({ state: "detached" });
        await small.getByRole("tab", { name: "Opponents" }).click();

        await small.getByRole("button", { name: "Bring it back" }).click();
        await page.getByRole("tab", { name: "Opponents", selected: true }).waitFor();
        const back = await inPage(page);
        expect(!back.small, "the small window stayed open");
        expect(back.focus === "Keep on top", `back in the page, focus is on "${back.focus}"`);

        // By the page's own button, then by closing the window.
        await moveOut(page);
        await page.getByRole("button", { name: "Bring it back" }).click();
        await page.getByRole("tab", { name: "Opponents", selected: true }).waitFor();
        small = await moveOut(page);
        await page.evaluate(() => globalThis.documentPictureInPicture.window.close());
        await page.getByRole("tab", { name: "Opponents", selected: true }).waitFor();
        expect(sockets.length === 1, `the draft was connected ${sockets.length} times`);

        // Gone with a reload, and offered again.
        await moveOut(page);
        await page.reload();
        await page.getByRole("button", { name: "Keep on top" }).waitFor();
        expect((await inSmall(page)) === null, "a small window outlived the page");

        // Leaving the draft from the small window closes it, with the form in the page.
        small = await moveOut(page);
        await small.getByRole("button", { name: "Your drafts" }).click();
        await page.locator(".otd-setup").waitFor();
        expect((await inSmall(page)) === null, "the small window outlived the draft");
    } catch (error) {
        problems.push(error.message.split("\n").slice(0, 4).join(" "));
    } finally {
        await context.close();
    }
    return problems.map((problem) => `${scheme}: ${problem}`);
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    // A screen with room: the browser keeps such a window under four fifths of it.
    // The whole Chromium, as the extension's checks use: the small one that Playwright starts
    // without a word opens every window at 800 px, whatever size was asked for.
    const browser = await launchBrowser({
        channel: "chromium",
        args: ["--screen-info={1600x1200}"],
    });
    const problems = [];
    try {
        for (const scheme of ["dark", "light"])
            problems.push(...(await tour(browser, base, scheme)));
    } finally {
        await browser.close();
        server.close();
    }
    for (const line of problems) console.error(line);
    check(
        problems.length === 0,
        `the draft keeps on top and comes back (${problems.length} faults)`,
    );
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

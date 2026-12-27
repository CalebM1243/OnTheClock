// "My list" in a live draft, in a real browser: the line on the Advice tab, the filter and
// the stars in Who lasts, on phones and a laptop, dark and light. A star is pressed and its
// save is watched; a failed save puts the star back.
//
//   npm run build:dashboard && node tests/e2e/my-list.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each. Nothing reaches the internet.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const NARROW = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1366, height: 768 } };
/** The recorded draft: two teams, ours second. Before the first pick, then on our turn. */
const WAITING = recorded.slice(0, 3);
const OUR_TURN = recorded.slice(3, 6);
/** The person's notes: two players still there, and the one the first pick takes. */
const NOTES = [
    { playerId: "sleeper:p000", tag: "target", note: "", updatedAt: "2027-08-01T00:00:00Z" },
    { playerId: "sleeper:p003", tag: "watch", note: "", updatedAt: "2027-08-01T00:00:00Z" },
    { playerId: "sleeper:p1", tag: "sleeper", note: "", updatedAt: "2027-08-01T00:00:00Z" },
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** What of the list's parts is cut off, or not the size a finger needs. */
const fitProblems = (page, touch) =>
    page.evaluate((touch) => {
        const lines = [];
        const line = document.querySelector(".otc-mine-line");
        if (line !== null) {
            const { height } = line.getBoundingClientRect();
            if (height > 50) lines.push(`the list's line is ${Math.round(height)} px high`);
            const rest = [...line.querySelectorAll(".otc-mine-rest")].filter(
                (part) => globalThis.getComputedStyle(part).display !== "none",
            );
            if (rest.length > 1) lines.push("the line counts the rest twice");
            for (const part of line.querySelectorAll(".otc-mine-one b, .otc-mine-rest")) {
                if (part.scrollWidth > part.clientWidth + 1)
                    lines.push(`"${part.textContent}" is cut off in the list's line`);
            }
        }
        for (const star of document.querySelectorAll(".otc-star")) {
            const box = star.getBoundingClientRect();
            if (touch && (box.width < 44 || box.height < 44))
                lines.push(`a star is ${Math.round(box.width)} x ${Math.round(box.height)} px`);
        }
        for (const name of document.querySelectorAll(".otc-starred .otc-player-name")) {
            if (
                name.scrollWidth > name.clientWidth + 1 ||
                name.scrollHeight > name.clientHeight + 1
            )
                lines.push(`the name "${name.textContent}" is cut off beside its star`);
        }
        return lines;
    }, touch);

async function tour(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const touch = settings.hasTouch === true;
    const shot = async (what) => {
        if (SHOTS === null) return;
        await page.screenshot({ path: join(SHOTS, `${what}-${device}-${scheme}.png`) });
    };
    const look = async (what) => {
        await page.waitForTimeout(350);
        for (const line of await fitProblems(page, touch)) problems.push(`${what}: ${line}`);
        for (const line of await pageProblems(page, null, settings))
            problems.push(`${what}: ${line}`);
        await shot(what);
    };
    const saves = [];
    let fail = false;
    let socket = null;
    try {
        await page.route("**/auth/me", (route) =>
            route.fulfill({ json: { google: false, signedIn: false, email: null } }),
        );
        await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
        await page.route("**/api/v1/board/notes", (route) => route.fulfill({ json: NOTES }));
        await page.route("**/api/v1/board/notes/*", (route) => {
            const request = route.request();
            const playerId = decodeURIComponent(request.url().split("/").pop());
            const body = JSON.parse(request.postData() ?? "{}");
            saves.push({ method: request.method(), playerId, ...body });
            if (fail) return route.fulfill({ status: 409, json: { detail: "full" } });
            return route.fulfill({
                json: { ...body, playerId, updatedAt: "2027-08-28T18:00:00Z" },
            });
        });
        await page.routeWebSocket(/\/channel$/, (ws) => {
            socket = ws;
            ws.onMessage(() => {
                for (const message of WAITING) ws.send(JSON.stringify(message));
            });
        });
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: 2 } }),
            );
        });
        await page.goto(`${base}/?draft=900001`);

        // The Advice tab, while the other team picks: the line names the list.
        const line = page.locator(".otc-mine-line");
        await line.waitFor();
        const said = await line.locator(".otc-sr").textContent();
        if (!/^My list: Player 0 56% to last, Player 3 100% to last\. Open my list\.$/.test(said))
            problems.push(`the line says "${said}"`);
        await look("line");

        // A tap opens Who lasts on the list.
        await line.click();
        const chip = page.getByRole("button", { name: "My list, 3" });
        await chip.waitFor();
        if ((await chip.getAttribute("aria-pressed")) !== "true")
            problems.push("the list was opened without its filter pressed");
        const rows = () => page.locator('[role="table"] .otc-row').count();
        if ((await rows()) !== 2) problems.push(`the list shows ${await rows()} rows, not 2`);
        await look("mine");

        // The whole table: a star on every row; one pressed is saved as a Target.
        await chip.click();
        await page.getByRole("button", { name: "Player 5 on my list" }).click();
        await page.waitForFunction(
            () =>
                document
                    .querySelector('[aria-label="Player 5 on my list"]')
                    ?.getAttribute("aria-pressed") === "true",
        );
        await page.getByRole("button", { name: "My list, 4" }).waitFor();
        const [saved] = saves;
        if (
            saves.length !== 1 ||
            saved.method !== "PUT" ||
            saved.playerId !== "sleeper:p005" ||
            saved.tag !== "target" ||
            saved.note !== ""
        )
            problems.push(`the star saved ${JSON.stringify(saves)}`);
        await look("starred");

        // A save the server refuses: the star goes back, and says so.
        fail = true;
        const other = page.getByRole("button", { name: "Player 6 on my list" });
        await other.click();
        await page.locator('.otc-star[data-failed="true"]').waitFor();
        if ((await other.getAttribute("aria-pressed")) !== "false")
            problems.push("a star stayed on though its save failed");
        await look("failed");
        fail = false;

        // The first pick takes one of the list: it is under the table, with who took it.
        for (const message of OUR_TURN) socket.send(JSON.stringify(message));
        await page.getByRole("button", { name: "My list, 4" }).click();
        await page.getByText(/^Gone: /).waitFor();
        if ((await rows()) !== 3)
            problems.push(`after the pick the list shows ${await rows()} rows`);
        await look("gone");
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((problem) => `${device} ${scheme}: ${problem}`);
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    const problems = [];
    try {
        for (const [device, settings] of Object.entries({
            phone: PHONE,
            narrow: NARROW,
            laptop: LAPTOP,
        }))
            for (const scheme of ["dark", "light"])
                problems.push(...(await tour(browser, base, device, settings, scheme)));
    } finally {
        await browser.close();
        server.close();
    }
    for (const line of problems) console.error(line);
    check(problems.length === 0, `the list reads well everywhere (${problems.length} faults)`);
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

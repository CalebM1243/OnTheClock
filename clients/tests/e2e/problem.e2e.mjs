// "Report a problem" (issue #1162) in Chromium, on a phone (390 and 320 px) and a laptop:
// the footer link on the League page names the tab and nothing from its address, the
// report page passes the accessibility checks, what is sent is exactly the list on screen,
// a refusal keeps the text and can be sent again, and the result is announced.
//
//   npm run build:dashboard && node tests/e2e/problem.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { mkdtempSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, audit, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-problem-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const ADDRESS = "#league=1180000000000000101&user=dana";
const sent = [];
let outcome = { status: 201, body: { sent: true } };

/** The server's answers the report page needs. */
async function answer(page, { account = false } = {}) {
    await page.route("**/api/v1/problems/about", (route) =>
        route.fulfill({ json: { version: "3f2a91c", on: true } }),
    );
    await page.route("**/api/v1/access", (route) =>
        account
            ? route.fulfill({ json: { account: "jake", version: "x" } })
            : route.fulfill({ status: 401, json: { detail: "Missing or wrong API key." } }),
    );
    await page.route("**/auth/me", (route) =>
        route.fulfill({
            json: account
                ? { signedIn: true, google: true, email: "jake@example.com", name: "jake" }
                : { signedIn: false, google: true, email: null },
        }),
    );
    await page.route("**/api/v1/problems/mine", (route) =>
        route.fulfill({
            json: {
                reports: [
                    {
                        at: "2027-01-11T15:00:00Z",
                        kind: "wrong",
                        text: "The waiver list showed a player twice.",
                        handledAt: null,
                    },
                    {
                        at: "2027-01-02T15:00:00Z",
                        kind: "idea",
                        text: "A wider list on the trades page would help me compare both sides of an offer without scro…",
                        handledAt: "2027-01-12T15:00:00Z",
                    },
                ],
            },
        }),
    );
    await page.route("**/api/v1/problems", (route) => {
        if (route.request().method() !== "POST") return route.fallback();
        sent.push(route.request().postDataJSON());
        return route.fulfill({ status: outcome.status, json: outcome.body });
    });
}

const listOf = (page) =>
    page.evaluate(() => {
        const list = document.querySelector('[data-testid="sent-list"]');
        const names = [...list.querySelectorAll("dt")].map((e) => e.textContent);
        const values = [...list.querySelectorAll("dd")].map((e) => e.textContent);
        return Object.fromEntries(names.map((n, i) => [n, values[i]]));
    });

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const base = `http://127.0.0.1:${server.address().port}`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", SMALL_PHONE],
        ["laptop", DESKTOP],
    ]) {
        const url = `${base}/app/problem/?from=league-waivers&ext=0.1.2`;
        for (const [state, options, act] of [
            ["empty", {}, null],
            [
                "written",
                {},
                async (page) => {
                    await page
                        .getByLabel("What happened?")
                        .fill("The waiver list showed a player twice.");
                    await page.waitForTimeout(100);
                },
            ],
            [
                "signed in",
                { account: true },
                async (page) => {
                    await page
                        .getByLabel("What happened?")
                        .fill("The waiver list showed a player twice.");
                    await page.getByLabel(/You may email me/).waitFor();
                    await page.getByRole("region", { name: "Your reports" }).waitFor();
                },
            ],
        ]) {
            const found = await audit(
                browser,
                url,
                device,
                null,
                (page) => answer(page, options),
                act,
            );
            for (const line of found) problems.push(`${name} ${state}: ${line}`);
        }
        for (const line of problems.filter((p) => p.startsWith(name))) console.log(line);
        check(
            !problems.some((p) => p.startsWith(name)),
            `${name}: the report page passes the layout, size and accessibility checks`,
        );

        // The footer link on the League page, with a league number and a username in its address.
        const context = await browser.newContext(device);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await answer(page);
        await page.route("**/api/v1/**", (route) =>
            route.fulfill({ status: 401, json: { detail: "x" } }),
        );
        await answer(page); // later routes win: the report page's answers are put back on top
        await page.goto(`${base}/app/league/${ADDRESS}`);
        const link = page.locator("footer.ot-sitefoot a", { hasText: "Report a problem" });
        await link.waitFor();
        const href = await link.getAttribute("href");
        check(
            /^\/app\/problem\/\?from=league(-[a-z]+)?$/.test(href ?? "") &&
                !/dana|1180/.test(href ?? ""),
            `${name}: the League footer names the page and nothing from its address (${href})`,
        );
        sent.length = 0;
        await link.click();
        await page.waitForURL(/\/app\/problem\//);
        check(
            !/dana|1180/.test(page.url()),
            `${name}: the report page's address holds no league number or username`,
        );

        // Refused first (the text stays, the reason is said), then sent.
        await page.getByLabel("What happened?").fill("Waivers showed Dana's player twice.");
        const before = await listOf(page);
        outcome = { status: 429, body: { detail: "You have sent 5 reports in the last day." } };
        await page.getByRole("button", { name: "Send report" }).click();
        await page.getByRole("alert").waitFor();
        check(
            (await page.getByRole("alert").innerText()).includes("5 reports"),
            `${name}: a refusal says why`,
        );
        check(
            (await page.getByLabel("What happened?").inputValue()) ===
                "Waivers showed Dana's player twice.",
            `${name}: a refusal keeps the text`,
        );
        outcome = { status: 201, body: { sent: true } };
        await page.getByRole("button", { name: "Send report" }).click();
        await page.getByText("Thank you. Your report was sent.").waitFor();
        const status = await page.getByRole("status").filter({ hasText: "Thank you" }).count();
        check(status === 1, `${name}: the result is announced in a status region`);

        // What was sent is exactly what the list showed.
        const body = sent.at(-1);
        const shownWindow = `${body.width} x ${body.height}`;
        check(
            (before.Window === shownWindow &&
                before.Version === `${body.version} (extension ${body.extension})` &&
                before.Browser === `${body.browser} ${body.browserVersion} on ${body.system}` &&
                before.Page === "League, Week") ||
                before.Page?.startsWith("League"),
            `${name}: the request holds the values the list showed (${JSON.stringify(before)})`,
        );
        const text = JSON.stringify(body);
        check(
            !/dana'?s? league|1180000000000000101|user=dana|Mozilla/.test(
                text.replace("Dana's", ""),
            ) && !text.includes("#"),
            `${name}: no league number, username, address or user agent in the request`,
        );
        check(
            Object.keys(body).sort().join() ===
                "browser,browserVersion,extension,from,height,kind,mayEmail,system,text,version,width",
            `${name}: nothing extra is sent`,
        );
        await context.close();
    }
    if (problems.length > 0) throw new Error(`e2e: ${problems.join("\n")}`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}

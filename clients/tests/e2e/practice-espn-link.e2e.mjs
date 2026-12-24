// "Practice in this league" for an ESPN league (#996), in a real Chromium against a
// stand-in server: the link's league is chosen, one press starts the draft in it, and a
// league the server hasn't kept is said so instead of replaced.
//
//   npm run build:dashboard && node tests/e2e/practice-espn-link.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the run stops after a minute.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000);

const LEAGUES = [
    { leagueId: "11", name: "Work", season: 2027, teams: 10, draftType: "snake", yourTeam: "A" },
    { leagueId: "22", name: "Family", season: 2027, teams: 12, draftType: "snake", yourTeam: "B" },
];

async function open(browser, base, query) {
    const page = await browser.newPage();
    page.setDefaultTimeout(WAIT);
    const posts = [];
    await page.route("**/api/v1/practice**", async (route) => {
        const request = route.request();
        if (request.url().endsWith("/espn-leagues")) {
            return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LEAGUES) });
        }
        if (request.method() === "POST") posts.push(JSON.parse(request.postData() ?? "{}"));
        return route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ detail: "stand-in" }) });
    });
    await page.goto(`${base}/practice/${query}`);
    await page.evaluate(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        ),
    );
    await page.reload();
    return { page, posts };
}

async function main() {
    const executablePath = process.env.OTC_CHROMIUM;
    if (executablePath && !existsSync(executablePath)) throw new Error("OTC_CHROMIUM is not there");
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const named = await open(browser, base, "?espn=22");
        const select = named.page.getByLabel("Which ESPN league?");
        await select.waitFor();
        await named.page.waitForFunction(
            () => document.querySelector("select")?.value === "22",
        );
        check((await select.inputValue()) === "22", "the league in the link is chosen");
        await named.page.getByRole("button", { name: "Start the practice draft" }).click();
        await named.page.waitForFunction(() => document.body.innerText.includes("stand-in"));
        check(named.posts[0]?.espnLeague === "22", "one press starts in that league");
        await named.page.close();

        const missing = await open(browser, base, "?espn=99");
        await missing.page.getByText(/Open this league on ESPN on your computer once/).waitFor();
        const disabled = await missing.page
            .getByRole("button", { name: "Start the practice draft" })
            .isDisabled();
        check(disabled, "an unkept league starts nothing in another one");
        await missing.page.close();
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
        console.error(error.message);
        process.exit(1);
    });

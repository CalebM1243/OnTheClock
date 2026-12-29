// What a page's own file says it asks the server for first (`early` in page.json, or in the
// file of a page under More) is asked for by a small script while the page's code is on its
// way (src/site/early-start.ts). Here every such page is opened twice: with that script told
// nothing, where the page must ask for each of those addresses by itself, letter for letter;
// and as built, where each must be asked for no more often than that: the page took the early
// answer over.
//
//   npm run build:dashboard && node tests/e2e/early-answers.e2e.mjs
//
// With SHOW=1 it also prints what else each page asks for. Made-up answers; nothing here
// reaches the internet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { EXTRA } from "../../scripts/gate-data.mjs";
import { readLeaguePages, readPages } from "../../scripts/pages.mjs";
import { PHONE, WAIT, check, lanes, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { LEAGUE } from "./league-answers.mjs";
import { answers, TOKEN } from "./screens.mjs";

const PERSON = "someone";
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three and a half minutes, giving up");
    process.exit(2);
}, 210_000);
const root = fileURLToPath(new URL("../..", import.meta.url));
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();

/** An `early` address as the early script fills it in for the league used here. */
const filled = (ask) =>
    ask
        .replace("{league}", `/api/v1/sleeper/leagues/${LEAGUE}`)
        .replace("{user}", `?user=${PERSON}`)
        .replace("{mine}", `user=${PERSON}&`);

/** Every address of the server's the page asked for, in order. */
async function visit(address, told) {
    const context = await browser.newContext({ ...PHONE, serviceWorkers: "block" });
    try {
        await context.addInitScript(
            ({ league, token, person }) => {
                const store = globalThis.localStorage;
                const said = { token, draftId: null, slots: {} };
                store.setItem("ontheclock.dashboard.v1", JSON.stringify(said));
                const chosen = { leagueId: league, username: person };
                store.setItem("ontheclock.league.v1", JSON.stringify(chosen));
            },
            { league: LEAGUE, token: TOKEN, person: PERSON },
        );
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        // Three seconds after a page is up it fetches the bar's other pages (fetchNext in
        // early-start.ts; bar-ahead.e2e.mjs checks that). On a busy machine that began before
        // the half second of quiet waited for below, and hundreds of files kept it from ever
        // being quiet: 15 s, a timeout. Without its list it fetches nothing.
        await page.route("**/app/next.json", (route) => route.abort());
        await answers(page);
        for (const [pattern, body] of EXTRA)
            await page.route(pattern, (route) => route.fulfill({ json: body }));
        if (!told)
            await page.route(`${base}/app/**/`, async (route) => {
                const html = await (await route.fetch()).text();
                const body = html.replace(/ data-asks='[^']*'/, "");
                await route.fulfill({ contentType: "text/html", body });
            });
        const asked = [];
        page.on("request", (request) => {
            const { pathname, search } = new URL(request.url());
            if (pathname.startsWith("/api/v1/")) asked.push(pathname + search);
        });
        await page.goto(`${base}${address}`, { waitUntil: "networkidle" });
        return asked;
    } finally {
        await context.close();
    }
}

const pages = [
    ...readPages().map(({ address, early }) => ({ address, early })),
    ...readLeaguePages().map(({ id, early }) => ({ address: `/app/league/#${id}`, early })),
].filter(({ early }) => early !== undefined);

const inLane = lanes(4);
const wrong = [];
await Promise.all(
    pages.map(({ address, early }) =>
        inLane(async () => {
            const [alone, both] = [await visit(address, false), await visit(address, true)];
            for (const path of early.map(filled)) {
                const [by, times] = [alone, both].map(
                    (all) => all.filter((one) => one === path).length,
                );
                if (by === 0) wrong.push(`${address} never asks for ${path}`);
                else if (times !== by)
                    wrong.push(`${address} asks ${times} times for ${path}, not ${by}`);
            }
            if (process.env.SHOW !== undefined) {
                const rest = [...new Set(alone)].filter((one) => !early.map(filled).includes(one));
                console.log(address, rest.join(" "));
            }
        }),
    ),
);
check(pages.length > 60, `${pages.length} pages say what they ask for first`);
check(wrong.length === 0, `each asks for just that, and not twice: ${wrong.join("; ")}`);

await browser.close();
server.close();
clearTimeout(watchdog);

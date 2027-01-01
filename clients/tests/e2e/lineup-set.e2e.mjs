// "Set my lineup on ESPN" from our own Lineup page, in a real Chromium with the real extension
// (issue #2010):
//
//   npm run build && node tests/e2e/lineup-set.e2e.mjs
//
// The page finds the extension, sends the person to its box, lists the moves, and after the yes
// the extension changes the lineup on ESPN once, checks it, and Undo puts it back. A signed-out
// ESPN and another site's page change nothing. A change ordered from a phone is picked up by the
// extension alone, once (#2011). ESPN and Handcuff's server are stand-ins on this
// machine, made-up league and players; nothing reaches the internet. OTC_SHOTS=<folder> keeps
// pictures.
import { execFileSync } from "node:child_process";
import {
    cpSync,
    existsSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    rmSync,
    statSync,
    writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import { createServer as httpsServer } from "node:https";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 20_000;
const SHOTS = process.env.OTC_SHOTS;
const READS = "lm-api-reads.fantasy.espn.com";
const WRITES = "lm-api-writes.fantasy.espn.com";
const LEAGUE = "1249989";
const EXTENSION = "cjmjobcinpmnllffdhhbledmoggcebai";
const TOKEN = "lineup-set-e2e-token-0123456789";
const watchdog = setTimeout(() => {
    console.error("e2e: still running after 120 seconds, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

// --- the made-up team: ESPN's numbers and spots ---
const MEN = {
    1: ["Sam Archer", "QB", 0, [0, 20]],
    2: ["Theo Banks", "RB", 2, [2, 23, 20]],
    3: ["Dre Dunn", "WR", 4, [4, 23, 20]],
    4: ["Kai Grant", "RB", 20, [2, 23, 20]],
};
const slots = Object.fromEntries(Object.entries(MEN).map(([id, man]) => [id, man[2]]));
const writes = [];
let signedOut = false;
const espnLeague = () => ({
    id: Number(LEAGUE),
    seasonId: 2026,
    scoringPeriodId: 14,
    status: { latestScoringPeriod: 14, finalScoringPeriod: 17 },
    settings: { rosterSettings: { lineupSlotCounts: { 0: 1, 2: 1, 4: 1, 20: 3 } } },
    teams: [
        {
            id: 3,
            owners: ["{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}"],
            roster: {
                entries: Object.entries(MEN).map(([id, [fullName, , , eligibleSlots]]) => ({
                    lineupSlotId: slots[id],
                    playerPoolEntry: { player: { id: Number(id), fullName, eligibleSlots } },
                })),
            },
        },
    ],
});

const bodyOf = async (request) => {
    let text = "";
    for await (const part of request) text += part;
    return text === "" ? null : JSON.parse(text);
};

function espnAnswer(host, request, body) {
    if (host === READS) return signedOut ? [401, {}] : [200, espnLeague()];
    writes.push({ url: request.url, body, method: request.method });
    for (const item of body.items) {
        if (slots[item.playerId] !== item.fromLineupSlotId) return [409, { details: [] }];
        slots[item.playerId] = item.toLineupSlotId;
    }
    return [200, {}];
}

// --- Handcuff's server: the pages, and the few answers they need ---
const kickoff = new Date(Date.now() + 3 * 3600_000).toISOString();
const player = (id) => ({
    playerId: String(id),
    name: MEN[id][0],
    position: MEN[id][1],
    team: "KC",
    injury: null,
    projected: id === 4 ? 14 : 8,
    counted: null,
    low: 3,
    high: 20,
    kickoff,
});
function lineup() {
    const made = slots[4] === 2;
    const seats = (rb) => [
        { slot: "QB", player: player(1) },
        { slot: "RB", player: player(rb) },
        { slot: "WR", player: player(3) },
    ];
    return {
        week: 14,
        team: "Maple Street Mules",
        opponent: "Harbor Herons",
        noOdds: null,
        notes: [],
        startersKnown: true,
        fine: made,
        oddsSet: made ? 0.55 : 0.41,
        oddsBest: 0.55,
        oddsIfTheyFix: null,
        pointsSet: made ? 111 : 98,
        pointsBest: 111,
        weeklySource: "espn",
        opponentPoints: 104,
        holes: [],
        changes: made
            ? []
            : [
                  {
                      start: player(4),
                      sit: player(2),
                      pointsChange: 6,
                      oddsChange: 0.14,
                      moves: [],
                  },
              ],
        upside: null,
        closeCalls: [],
        best: seats(4),
        ...(made ? {} : { setSeats: seats(2) }),
        projectionsAt: new Date().toISOString(),
    };
}

const orders = new Map();
/** The change ordered from a phone that waits for this computer, and how often it was asked for. */
let fromPhone = null;
let asks = 0;
const TAKER = "t".repeat(32);

function nextOrder(body) {
    asks += 1;
    const mine = fromPhone !== null && body.leagues.includes(LEAGUE) ? fromPhone : null;
    fromPhone = null;
    if (mine !== null) orders.get(mine).taker = TAKER;
    const order = mine === null ? null : { id: mine, leagueId: LEAGUE, taker: TAKER };
    return [200, { order, again: 300 }];
}
let agreed = false;
const NOTICE = "Made-up words for this test, first part.\n\nThe second part.";
const SPOTS = { 0: "QB", 2: "RB", 4: "WR", 20: "BN" };

function makeOrder(body) {
    const undone = orders.get(body.undo);
    const moves = undone
        ? undone.moves.map((m) => [m.playerId, m.fromSlot])
        : [
              [4, 2],
              [2, 20],
          ];
    const order = {
        id: String(orders.size).repeat(32),
        leagueId: LEAGUE,
        season: 2026,
        week: 14,
        teamId: 3,
        moves: moves.map(([id, toSlot]) => ({
            playerId: id,
            name: MEN[id][0],
            fromSlot: slots[id],
            toSlot,
            spot: SPOTS[toSlot],
        })),
        before: Object.keys(MEN).map((id) => ({ playerId: Number(id), slot: slots[id] })),
        state: "waiting",
        reason: null,
        undoes: body.undo ?? null,
    };
    orders.set(order.id, order);
    return [200, order];
}

function orderAnswer(rest, method, body, byExtension) {
    if (rest === "" && method === "POST") return makeOrder(body);
    const [, id, what] = rest.split("/");
    const order = orders.get(id);
    if (order === undefined || !byExtension) return [404, {}];
    if (what !== undefined && body.taker !== order.taker) return [409, {}];
    if (what === "start") {
        if (order.state !== "waiting") return [409, {}];
        order.state = "sending";
    }
    if (what === "result") order.state = body.outcome;
    return [200, order];
}

function answer(path, method, body, byExtension) {
    if (path === "/auth/me")
        return [
            200,
            {
                google: true,
                signedIn: true,
                email: "someone@example.com",
                features: ["espn_lineup_write"],
            },
        ];
    if (path === "/api/v1/espn/lineup-notice") {
        if (method === "PUT") agreed = body.version === "v1";
        return [200, { text: NOTICE, version: "v1", agreed, extensions: [EXTENSION] }];
    }
    if (path === "/api/v1/espn/lineup-orders/next")
        return byExtension ? nextOrder(body) : [404, {}];
    const base = `/api/v1/espn/leagues/${LEAGUE}/lineup`;
    if (path === base) return [200, lineup()];
    if (path.startsWith(`${base}/orders`))
        return orderAnswer(path.slice(`${base}/orders`.length), method, body, byExtension);
    return byExtension ? [200, {}] : [503, { detail: "Not found" }];
}

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };
const site = createServer(async (request, response) => {
    const { pathname } = new URL(request.url, "http://x");
    if (pathname.startsWith("/app/")) {
        const asked = join(root, "dist/dashboard", normalize(pathname.slice(4)));
        const file =
            existsSync(asked) && statSync(asked).isFile() ? asked : join(asked, "index.html");
        response.setHeader("content-type", TYPES[extname(file)] ?? "application/octet-stream");
        response.end(existsSync(file) ? readFileSync(file) : "");
        return;
    }
    const body = await bodyOf(request);
    const byExtension = request.headers.authorization === `Bearer ${TOKEN}`;
    const [status, said] = answer(pathname, request.method, body, byExtension);
    response.writeHead(status, { "content-type": "application/json" });
    response.end(JSON.stringify(said));
});

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-lineup-set-"));
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
    const manifestPath = join(extension, "manifest.json");
    execFileSync(
        "openssl",
        [
            ...["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"],
            ...["-subj", `/CN=${READS}`, "-keyout", join(work, "key.pem")],
            ...["-out", join(work, "cert.pem")],
        ],
        { stdio: "ignore" },
    );
    const tls = {
        key: readFileSync(join(work, "key.pem")),
        cert: readFileSync(join(work, "cert.pem")),
    };
    const espn = httpsServer(tls, async (request, response) => {
        const body = await bodyOf(request);
        const [status, said] = espnAnswer(request.headers.host.split(":")[0], request, body);
        response.writeHead(status, { "content-type": "application/json" });
        response.end(JSON.stringify(said));
    });
    await new Promise((resolve) => espn.listen(0, "127.0.0.1", resolve));
    await new Promise((resolve) => site.listen(0, "127.0.0.1", resolve));
    const base = `http://127.0.0.1:${site.address().port}`;
    const at = `127.0.0.1:${espn.address().port}`;

    const profile = join(work, "profile");
    mkdirSync(join(profile, "Default"), { recursive: true });
    writeFileSync(
        join(profile, "Default", "Preferences"),
        JSON.stringify({ extensions: { ui: { developer_mode: true } } }),
    );
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        viewport: { width: 1280, height: 900 },
        deviceScaleFactor: SHOTS ? 2 : 1,
        reducedMotion: "reduce",
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [
            `--disable-extensions-except=${extension}`,
            `--load-extension=${extension}`,
            `--host-resolver-rules=MAP ${READS} ${at}, MAP ${WRITES} ${at}`,
            "--ignore-certificate-errors",
            "--no-proxy-server",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessChecks",
        ],
    });
    context.setDefaultTimeout(WAIT);
    try {
        const worker =
            context.serviceWorkers().find((w) => w.url().includes("background")) ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        check(new URL(worker.url()).host === EXTENSION, "the extension has its own fixed id");
        await agreeFirst(worker);
        await worker.evaluate(
            ([serverUrl, token]) => globalThis.chrome.storage.local.set({ serverUrl, token }),
            [base, TOKEN],
        );

        const page = await context.newPage();
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        const sheet = page.locator("dialog.otl-hand[open]");
        const press = (name) => sheet.getByRole("button", { name, exact: true }).click();
        const said = (words) => sheet.getByRole("status").filter({ hasText: words }).waitFor();
        const shot = async (name) => {
            if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`) });
        };
        page.setDefaultTimeout(8000);
        const open = async () => {
            await page.goto("about:blank"); // so the same address loads anew
            await page.goto(`${base}/app/league/#lineup/espn/${LEAGUE}`);
            await page.getByRole("button", { name: "Set it on ESPN" }).click();
            await sheet.waitFor();
        };

        // 1. The words first, then the box in the extension.
        await open();
        await press("Set my lineup on ESPN");
        await sheet.getByText("The second part.").waitFor();
        await shot("1-first-time");
        await press("I agree");
        await sheet.getByRole("heading", { name: "Let the extension do it" }).waitFor();
        await press("Open the extension");
        // The page that opened at install, or a new one.
        const isSettings = (one) => one.url().includes("/options.html");
        const settings =
            context.pages().find(isSettings) ??
            (await context.waitForEvent("page", { predicate: isSettings }));
        const box = settings.locator("#lineup-on");
        await box.waitFor();
        check(!(await box.isChecked()), "the extension's page opens with the box, not ticked");
        if (SHOTS) await settings.screenshot({ path: join(SHOTS, "2-extension.png") });
        await settings.evaluate(() => {
            globalThis.chrome.permissions.request = () => Promise.resolve(false);
        });
        await box.click();
        await settings.getByText("Chrome did not allow it").waitFor();
        check(!(await box.isChecked()), "after a no to Chrome it stays off");
        check(writes.length === 0, "nothing was sent to ESPN so far");

        // 2. Chrome's own question can't be pressed by a test: the host goes into the manifest.
        const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
        manifest.host_permissions.push(`https://${WRITES}/*`);
        writeFileSync(manifestPath, JSON.stringify(manifest));
        const reloaded = context.waitForEvent("serviceworker", { timeout: WAIT });
        await worker.evaluate(() => globalThis.chrome.runtime.reload()).catch(() => undefined);
        await settings.close().catch(() => undefined);
        const again = await context.newPage();
        for (let tries = 0; tries < 50; tries += 1) {
            const there = await again
                .goto(`chrome-extension://${EXTENSION}/options.html`)
                .then(() => true)
                .catch(() => false);
            if (there) break;
            await new Promise((resolve) => setTimeout(resolve, 200));
        }
        await reloaded;
        await again.locator("#lineup-on:checked").waitFor();
        check(true, "once allowed, the box shows it");
        // As if the league had been opened on ESPN here. (A new sign-in forgets the leagues, so
        // this comes after it.)
        await again.evaluate((leagueId) => {
            const now = Date.now();
            const read = { lastSentAt: now, lastHistoryAt: now, problem: null };
            return globalThis.chrome.storage.local.set({
                espnBackgroundLeagues: [{ leagueId, season: 2026, teamId: 3, ...read }],
            });
        }, LEAGUE);
        await again.close();

        // 3. The list, no, and then yes.
        await open();
        await press("Set my lineup on ESPN");
        await sheet.getByRole("heading", { name: "Change your ESPN lineup?" }).waitFor();
        const moves = await sheet.locator(".otl-set-moves li").allTextContents();
        check(
            moves.join("; ") === "Kai Grant to RB; Theo Banks to your bench",
            `every move is listed (${moves.join("; ")})`,
        );
        await shot("3-confirm");
        const axe = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
        await page.addScriptTag({ content: readFileSync(axe, "utf8") });
        const faults = await page.evaluate(async () => {
            const dialog = document.querySelector("dialog.otl-hand");
            const { violations } = await globalThis.axe.run(dialog);
            return violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`);
        });
        check(faults.length === 0, `axe finds nothing in the question ${faults.join("; ")}`);
        await press("Cancel");
        check(writes.length === 0, "a no sends nothing");
        await press("Set my lineup on ESPN");
        await press("Yes, change it on ESPN");
        await said("Done. ESPN shows your new lineup.");
        await said("All set. Your lineup matches the advice.");
        await shot("4-done");
        check(
            writes.length === 1 && slots[4] === 2 && slots[2] === 20,
            "ESPN has it, in one request",
        );
        check(
            writes[0].method === "POST" &&
                writes[0].url.endsWith(
                    `/seasons/2026/segments/0/leagues/${LEAGUE}/transactions/`,
                ) &&
                writes[0].body.type === "ROSTER" &&
                writes[0].body.items.every((item) => item.type === "LINEUP"),
            "the request moves players in the lineup and does nothing else",
        );

        // 4. Undo.
        await press("Undo");
        await press("Yes, put it back");
        await said("Done. ESPN shows your old lineup.");
        check(writes.length === 2 && slots[4] === 20 && slots[2] === 2, "Undo puts it back");

        // 5. Signed out of ESPN: it says so and sends nothing.
        await open();
        signedOut = true;
        await press("Set my lineup on ESPN");
        await press("Yes, change it on ESPN");
        await said("You are signed out of ESPN in this browser.");
        await shot("5-signed-out");
        check(writes.length === 2, "signed out of ESPN, nothing is sent");
        signedOut = false;

        // 6. Ordered from a phone: no page of ours is open, and the extension's alarm does it.
        await page.goto("about:blank");
        const [, ordered] = makeOrder({});
        fromPhone = ordered.id;
        const before = asks;
        const wake = await context.newPage();
        await wake.goto(`chrome-extension://${EXTENSION}/options.html`);
        const ring = () =>
            wake.evaluate(() =>
                globalThis.chrome.alarms.create("ontheclock-lineup-ask", { when: Date.now() }),
            );
        const until = async (done) => {
            for (let tries = 0; tries < 100 && !done(); tries += 1)
                await new Promise((resolve) => setTimeout(resolve, 100));
        };
        await ring();
        await until(() => ordered.state === "done" && asks >= before + 2);
        check(ordered.state === "done", "a change ordered from a phone is made and checked");
        check(writes.length === 3 && slots[4] === 2, "ESPN has it, in one request");
        check(asks === before + 2, "then it asks once more, and no further");
        await ring();
        await until(() => asks > before + 2);
        check(writes.length === 3, "asking again changes nothing");
        await wake.close();

        // 7. Another site can't reach the extension at all.
        const other = await context.newPage();
        await other.route("https://other.example/**", (route) =>
            route.fulfill({ contentType: "text/html", body: "<!doctype html><title>x</title>" }),
        );
        await other.goto("https://other.example/app/");
        const reach = await other.evaluate(() => typeof globalThis.chrome?.runtime?.sendMessage);
        check(reach === "undefined", "another site's page has no way to the extension");
        await other.goto(`${base}/elsewhere`);
        const outside = await other.evaluate(() => typeof globalThis.chrome?.runtime?.sendMessage);
        check(outside === "undefined", "nor has a page of our server outside the app");
    } catch (error) {
        if (SHOTS)
            await context
                .pages()
                .at(-1)
                ?.screenshot({ path: join(SHOTS, "failed.png") });
        throw error;
    } finally {
        await context.close();
        espn.close();
        site.close();
        rmSync(work, { recursive: true, force: true });
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
        process.exit(0);
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });

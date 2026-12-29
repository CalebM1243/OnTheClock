// An ESPN league opened once stays current with no tab open, in a real Chromium
// (src/extension/espn-background.ts):
//
//   npm run build:extension && node tests/e2e/espn-background.e2e.mjs
//
// A stand-in for lm-api-reads.fantasy.espn.com (HTTPS, a throwaway certificate, reached
// through --host-resolver-rules) and a stand-in for Handcuff's server. The test opens
// a league page, closes the tab, rings the worker's alarm and checks that the server gets
// a fresh snapshot, and that the worker's own request to ESPN carried the login cookie
// (Chrome adds it because of the host permission). The same again after the extension
// reloads itself. Nothing reaches the internet; every wait has a limit and the run is
// cut off after two minutes.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as httpServer } from "node:http";
import { createServer as httpsServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 20_000;
const HOST = "lm-api-reads.fantasy.espn.com";
const SWID = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const TOKEN = "espn-background-e2e-token-0123456789";
const LEAGUE_ID = "1249989";
const BACKGROUND_ALARM = "ontheclock-espn-background";
const RELOAD_ALARM = "ontheclock-dev-reload";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 120 seconds, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

async function until(what, test, ms = WAIT) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
        const found = test();
        if (found) return found;
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    throw new Error(`e2e: gave up waiting for ${what}`);
}

function player(id, position) {
    return {
        id,
        fullName: `Player ${id}`,
        defaultPositionId: position,
        proTeamId: 12,
        injuryStatus: "ACTIVE",
        stats: [
            {
                seasonId: 2026,
                scoringPeriodId: 14,
                statSourceId: 0,
                statSplitTypeId: 1,
                appliedTotal: 9,
            },
            {
                seasonId: 2026,
                scoringPeriodId: 14,
                statSourceId: 1,
                statSplitTypeId: 1,
                appliedTotal: 14,
            },
        ],
    };
}

/** A small made-up league: the person's team (3) owns SWID. */
const LEAGUE = {
    id: Number(LEAGUE_ID),
    scoringPeriodId: 14,
    status: { finalScoringPeriod: 17 },
    settings: {
        rosterSettings: { lineupSlotCounts: { 0: 1, 2: 2, 20: 6 } },
        scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 6 },
    },
    teams: [
        {
            id: 3,
            owners: [SWID],
            roster: {
                entries: [
                    { lineupSlotId: 0, playerPoolEntry: { player: player(1, 1) } },
                    { lineupSlotId: 2, playerPoolEntry: { player: player(2, 2) } },
                ],
            },
        },
        { id: 5, owners: ["{99999999-0000-4000-8000-ABCDEFABCDEF}"], roster: { entries: [] } },
    ],
};

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-espn-bg-"));
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
    const manifest = JSON.parse(readFileSync(join(extension, "manifest.json"), "utf8"));
    check(
        manifest.host_permissions.includes(`https://${HOST}/*`) &&
            manifest.permissions.includes("alarms") &&
            !manifest.permissions.includes("cookies"),
        "the build has the ESPN host permission and alarms, and no cookies permission",
    );

    // The stand-in ESPN: remembers each request's cookie and origin.
    execFileSync(
        "openssl",
        [
            ...["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"],
            ...["-subj", `/CN=${HOST}`, "-keyout", join(work, "key.pem")],
            ...["-out", join(work, "cert.pem")],
        ],
        { stdio: "ignore" },
    );
    const espnRequests = [];
    const espn = httpsServer(
        { key: readFileSync(join(work, "key.pem")), cert: readFileSync(join(work, "cert.pem")) },
        (request, response) => {
            const cors = {
                "access-control-allow-origin": "https://fantasy.espn.com",
                "access-control-allow-credentials": "true",
                "access-control-allow-headers": "x-fantasy-filter",
            };
            if (request.method === "OPTIONS") {
                response.writeHead(204, cors).end();
                return;
            }
            espnRequests.push({
                url: request.url ?? "",
                cookie: request.headers.cookie ?? "",
                origin: request.headers.origin ?? "",
            });
            const body = request.url?.includes("kona_player_info")
                ? { players: [], positionAgainstOpponent: {} }
                : LEAGUE;
            response.writeHead(200, { ...cors, "content-type": "application/json" });
            response.end(JSON.stringify(body));
        },
    );
    await new Promise((resolve) => espn.listen(0, "127.0.0.1", resolve));

    // The stand-in Handcuff server: takes the posts and says yes.
    const posts = [];
    const ours = httpServer((request, response) => {
        const chunks = [];
        request.on("data", (chunk) => chunks.push(chunk));
        request.on("end", () => {
            posts.push({
                url: request.url ?? "",
                auth: request.headers.authorization ?? "",
                body: Buffer.concat(chunks).toString("utf8"),
            });
            response.writeHead(200, { "content-type": "application/json" });
            response.end("{}");
        });
    });
    // A draft's live channel: opened and closed at once with 1000, "the draft is over".
    let finishedDrafts = 0;
    ours.on("upgrade", (request, socket) => {
        const accept = createHash("sha1")
            .update(`${request.headers["sec-websocket-key"]}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`)
            .digest("base64");
        socket.write(
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n" +
                `Connection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`,
        );
        socket.on("error", () => undefined);
        socket.end(Buffer.from([0x88, 0x02, 0x03, 0xe8]));
        finishedDrafts += 1;
    });
    await new Promise((resolve) => ours.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${ours.address().port}`;
    const waiversPosts = () => posts.filter((p) => p.url.endsWith(`/${LEAGUE_ID}/waivers`));

    const profile = join(work, "profile");
    mkdirSync(join(profile, "Default"), { recursive: true });
    writeFileSync(
        join(profile, "Default", "Preferences"),
        JSON.stringify({ extensions: { ui: { developer_mode: true } } }),
    );
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [
            `--disable-extensions-except=${extension}`,
            `--load-extension=${extension}`,
            `--host-resolver-rules=MAP ${HOST} 127.0.0.1:${espn.address().port}`,
            "--ignore-certificate-errors",
            "--no-proxy-server",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessChecks",
        ],
    });
    context.setDefaultTimeout(WAIT);
    try {
        const workerNow = () =>
            context.serviceWorkers().find((w) => w.url().includes("background"));
        let worker =
            workerNow() ?? (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        await agreeFirst(worker);
        await worker.evaluate(
            ([url, token]) => globalThis.chrome.storage.local.set({ serverUrl: url, token }),
            [serverUrl, TOKEN],
        );
        await context.addCookies([
            { name: "SWID", value: SWID, domain: ".fantasy.espn.com", path: "/", secure: true },
            {
                name: "espn_s2",
                value: "secret-session",
                domain: ".fantasy.espn.com",
                path: "/",
                secure: true,
                httpOnly: true,
            },
        ]);
        await context.route("https://fantasy.espn.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in league page</h1></body></html>",
            }),
        );

        // 1. The visit.
        const page = await context.newPage();
        await page.goto(
            `https://fantasy.espn.com/football/team?leagueId=${LEAGUE_ID}&seasonId=2026`,
        );
        await until("the visit's snapshot", () => waiversPosts().length >= 1);
        check(true, "a visit to the league page sends its snapshot");
        const kept = async () =>
            (
                await worker.evaluate(() =>
                    globalThis.chrome.storage.local.get("espnBackgroundLeagues"),
                )
            ).espnBackgroundLeagues;
        let leagues;
        await until("the league remembered", () => {
            void kept().then((value) => (leagues = value));
            return Array.isArray(leagues) && leagues.length === 1;
        });
        check(
            JSON.stringify(Object.keys(leagues[0]).sort()) ===
                JSON.stringify(
                    [
                        "lastHistoryAt",
                        "lastSentAt",
                        "leagueId",
                        "problem",
                        "season",
                        "teamId",
                    ].sort(),
                ) && leagues[0].teamId === 3,
            "the league is remembered with exactly six facts and the right team",
        );
        await page.close();
        // The page may still have been reading history when it closed: wait until ESPN has
        // heard nothing for half a second, or a late page request counts as the worker's.
        let heard = -1;
        const quietBy = Date.now() + WAIT;
        while (heard !== espnRequests.length) {
            if (Date.now() > quietBy) throw new Error("e2e: ESPN's requests never settled");
            heard = espnRequests.length;
            await new Promise((resolve) => setTimeout(resolve, 500));
        }

        // 2. No tab open: ring the alarm after the league has gone stale.
        async function makeStaleAndWake(w) {
            await w.evaluate(async (name) => {
                const got = await globalThis.chrome.storage.local.get("espnBackgroundLeagues");
                const old = Date.now() - 3 * 3_600_000;
                await globalThis.chrome.storage.local.set({
                    espnBackgroundLeagues: got.espnBackgroundLeagues.map((l) => ({
                        ...l,
                        lastSentAt: old,
                        lastHistoryAt: Date.now(),
                    })),
                });
                await globalThis.chrome.alarms.create(name, { when: Date.now() });
            }, BACKGROUND_ALARM);
        }
        const before = waiversPosts().length;
        const requestsBefore = espnRequests.length;
        await makeStaleAndWake(worker);
        await until("a background snapshot", () => waiversPosts().length > before);
        const fromWorker = espnRequests.slice(requestsBefore);
        check(fromWorker.length >= 2, "the worker asked ESPN for the league itself");
        check(
            fromWorker.every((r) => r.cookie.includes("SWID=") && r.cookie.includes("espn_s2=")),
            "every background request to ESPN carried the login cookie",
        );
        check(
            fromWorker.every((r) => !r.origin.startsWith("https://fantasy.espn.com")),
            "the requests came from the extension, not from a page",
        );

        // A finished draft left open in a tab does not hold the reads back.
        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        const draft = await context.newPage();
        await draft.goto("https://sleeper.com/draft/nfl/123");
        await until("the finished draft's channel", () => finishedDrafts >= 1);
        // The worker hears the close a moment after the server sends it.
        await new Promise((resolve) => setTimeout(resolve, 1_000));
        const whileOpen = waiversPosts().length;
        await makeStaleAndWake(worker);
        await until(
            "a snapshot with the finished draft open",
            () => waiversPosts().length > whileOpen,
        );
        check(true, "a finished draft left open in a tab does not stop the background reads");
        await draft.close();

        // 3. No login anywhere we keep or send.
        const dump = JSON.stringify(
            await worker.evaluate(() => globalThis.chrome.storage.local.get(null)),
        );
        const sent = posts.map((p) => p.body).join("\n");
        const secrets = [SWID, "0A1B2C3D", "secret-session", "espn_s2"];
        check(
            secrets.every((s) => !dump.includes(s) && !sent.includes(s)),
            "no SWID or cookie is in storage or in anything sent to the server",
        );

        // 4. After the extension reloads itself.
        const builtAs = readFileSync(join(extension, "dev-build.txt"), "utf8").trim();
        const background = join(extension, "background.js");
        const code = readFileSync(background, "utf8");
        writeFileSync(
            background,
            `globalThis.__otcRebuilt = true;\n${code.replaceAll(builtAs, "rebuilt-0001")}`,
        );
        writeFileSync(join(extension, "dev-build.txt"), "rebuilt-0001\n");
        const reloaded = context.waitForEvent("serviceworker", { timeout: WAIT });
        await worker.evaluate(
            (name) => globalThis.chrome.alarms.create(name, { when: Date.now() }),
            RELOAD_ALARM,
        );
        await reloaded;
        let fresh;
        await until("the reloaded worker", () => {
            for (const running of context.serviceWorkers()) {
                if (running === worker) continue;
                void running
                    .evaluate(() => globalThis.__otcRebuilt)
                    .then((flag) => flag === true && (fresh = running))
                    .catch(() => undefined);
            }
            return fresh !== undefined;
        });
        check(true, "the extension reloaded itself into the new build");
        worker = fresh;
        const afterReload = waiversPosts().length;
        await makeStaleAndWake(worker);
        await until("a snapshot after the reload", () => waiversPosts().length > afterReload);
        check(true, "after the reload the league is read in the background again");
    } finally {
        await context.close();
        espn.close();
        ours.close();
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

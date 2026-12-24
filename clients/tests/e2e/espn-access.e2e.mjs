// The Chrome Web Store build reads ESPN only when asked (issue #1112), in a real Chromium:
//
//   node tests/e2e/espn-access.e2e.mjs
//
// Builds that build itself. A league opened on ESPN is read and sent; with the tab closed
// nothing more is asked of ESPN; saying no to the settings switch leaves it off with one
// sentence; with the permission the league is read again with no tab. Stand-ins for ESPN
// and for Handcuff's server; nothing reaches the internet.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as httpsServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 20_000;
const HOST = "lm-api-reads.fantasy.espn.com";
const SERVER = "ontheclock-production.up.railway.app";
const SWID = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const TOKEN = "espn-background-e2e-token-0123456789";
const LEAGUE_ID = "1249989";
const BACKGROUND_ALARM = "ontheclock-espn-background";
const DENIED = "Chrome did not allow it, so ESPN leagues are only read when you open them.";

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
    const work = mkdtempSync(join(tmpdir(), "ontheclock-espn-access-"));
    // The Web Store build, in its own folder: the other checks use dist/extension.
    const built = join(root, "dist", "e2e-webstore");
    execFileSync(
        process.execPath,
        [join(root, "scripts/build-extension.mjs"), "--webstore", "--out", built],
        { stdio: "inherit", timeout: 90_000 },
    );
    const extension = join(work, "extension");
    cpSync(built, extension, { recursive: true });
    const manifestPath = join(extension, "manifest.json");
    const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
    check(
        manifest.host_permissions.length === 1 &&
            !manifest.host_permissions[0].includes("espn") &&
            manifest.optional_host_permissions.includes(`https://${HOST}/*`),
        "the store build asks for ESPN's data host only when needed",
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

    // The stand-in for Handcuff's own server, the only one the store build talks to: the
    // browser is told its address is this machine.
    const posts = [];
    const tls = {
        key: readFileSync(join(work, "key.pem")),
        cert: readFileSync(join(work, "cert.pem")),
    };
    const ours = httpsServer(tls, (request, response) => {
        const cors = {
            "access-control-allow-origin": "*",
            "access-control-allow-headers": "authorization, content-type",
            "access-control-allow-methods": "GET, POST, DELETE",
        };
        if (request.method === "OPTIONS") {
            response.writeHead(204, cors).end();
            return;
        }
        request.resume();
        request.on("end", () => {
            posts.push(request.url ?? "");
            response.writeHead(200, { ...cors, "content-type": "application/json" });
            response.end("{}");
        });
    });
    await new Promise((resolve) => ours.listen(0, "127.0.0.1", resolve));
    const serverUrl = `https://${SERVER}`;
    const waiversPosts = () => posts.filter((url) => url.endsWith(`/${LEAGUE_ID}/waivers`));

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
            `--host-resolver-rules=MAP ${HOST} 127.0.0.1:${espn.address().port}, ` +
                `MAP ${SERVER} 127.0.0.1:${ours.address().port}`,
            "--ignore-certificate-errors",
            "--no-proxy-server",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessChecks",
        ],
    });
    context.setDefaultTimeout(WAIT);
    try {
        let worker =
            context.serviceWorkers().find((w) => w.url().includes("background")) ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const id = new URL(worker.url()).host;
        await agreeFirst(worker);
        await worker.evaluate(
            ([url, token]) => globalThis.chrome.storage.local.set({ serverUrl: url, token }),
            [serverUrl, TOKEN],
        );
        await context.addCookies([
            { name: "SWID", value: SWID, domain: ".fantasy.espn.com", path: "/", secure: true },
        ]);
        await context.route("https://fantasy.espn.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in league page</h1></body></html>",
            }),
        );
        const kept = () =>
            worker.evaluate(async () => {
                const got = await globalThis.chrome.storage.local.get("espnBackgroundLeagues");
                return got.espnBackgroundLeagues ?? [];
            });
        async function makeStaleAndWake() {
            await worker.evaluate(async (name) => {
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

        // 1. A league opened on ESPN is read and sent.
        const page = await context.newPage();
        await page.goto(
            `https://fantasy.espn.com/football/team?leagueId=${LEAGUE_ID}&seasonId=2026`,
        );
        await until("the visit's snapshot", () => waiversPosts().length >= 1);
        check(true, "a visit to the league page sends its snapshot");
        for (let tries = 0; (await kept()).length === 0 && tries < 100; tries += 1)
            await new Promise((resolve) => setTimeout(resolve, 100));
        check((await kept()).length === 1, "the visit is remembered");
        await page.close();

        // 2. Closing the tab ends the reads.
        const asked = espnRequests.length;
        const sent = waiversPosts().length;
        await makeStaleAndWake();
        await new Promise((resolve) => setTimeout(resolve, 4000));
        check(
            espnRequests.length === asked && waiversPosts().length === sent,
            "with no tab open and no permission, ESPN is not asked",
        );

        // 3. Saying no leaves the switch off, with one sentence.
        const settings = await context.newPage();
        await settings.goto(`chrome-extension://${id}/options.html`);
        const box = settings.locator("#espn-on");
        check(!(await box.isChecked()), "the switch starts off");
        await settings.evaluate(() => {
            globalThis.chrome.permissions.request = () => Promise.resolve(false);
        });
        await box.click();
        await settings.locator("#espn-on-result", { hasText: DENIED }).waitFor();
        check(!(await box.isChecked()), "after a no the switch is still off");
        await settings.close();

        // 4. Saying yes. Chrome's own prompt can't be pressed by a test, so the grant is
        // made the other way there is: the host moved into the manifest, and a reload.
        manifest.host_permissions.push(`https://${HOST}/*`);
        writeFileSync(manifestPath, JSON.stringify(manifest));
        const reloaded = context.waitForEvent("serviceworker", { timeout: WAIT });
        await worker.evaluate(() => globalThis.chrome.runtime.reload()).catch(() => undefined);
        const again = await context.newPage();
        for (let tries = 0; tries < 50; tries += 1) {
            const opened = await again
                .goto(`chrome-extension://${id}/options.html`)
                .then(() => true)
                .catch(() => false);
            if (opened) break;
            await new Promise((resolve) => setTimeout(resolve, 200));
        }
        worker = await reloaded;
        await again.locator("#espn-on:checked").waitFor();
        check(true, "with the permission the switch is on");
        const before = waiversPosts().length;
        const requestsBefore = espnRequests.length;
        await makeStaleAndWake();
        await until("a background snapshot", () => waiversPosts().length > before);
        check(
            espnRequests.slice(requestsBefore).every((r) => r.cookie.includes("SWID=")),
            "the worker reads the league itself, with the ESPN login",
        );
    } finally {
        await context.close();
        espn.close();
        ours.close();
        rmSync(work, { recursive: true, force: true });
        rmSync(built, { recursive: true, force: true });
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

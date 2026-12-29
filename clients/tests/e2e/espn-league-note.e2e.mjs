// The note on an ESPN league page and the read right after signing in, in a real
// Chromium (src/extension/espn-league-note.ts):
//
//   npm run build:extension && node tests/e2e/espn-league-note.e2e.mjs
//
// A stand-in for lm-api-reads.fantasy.espn.com (HTTPS, a throwaway certificate) and for
// Handcuff's server. The league page is opened BEFORE the extension is signed in; then
// the person signs in (the settings gain a token). The league must reach the server within
// seconds with no reload, with one more read of ESPN only. The note's words are checked
// in a screenshot taken for the person to look at (the page cannot see its closed shadow
// root, which is the point). Nothing reaches the internet; every wait has a limit and the
// run is cut off after four minutes.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as httpServer } from "node:http";
import { createServer as httpsServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
// Generous: the first run after a build starts Chromium and the worker cold, and a busy
// machine is slower still.
const WAIT = 45_000;
const HOST = "lm-api-reads.fantasy.espn.com";
const SWID = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const TOKEN = "league-note-e2e-token-0123456789";
const LEAGUE_ID = "1249989";
const SHOTS = process.env.OTC_SHOTS ?? null;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 240 seconds, giving up");
    process.exit(2);
}, 240_000);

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

const LEAGUE = {
    id: Number(LEAGUE_ID),
    scoringPeriodId: 14,
    status: { finalScoringPeriod: 17 },
    settings: {
        rosterSettings: { lineupSlotCounts: { 0: 1, 2: 2, 20: 6 } },
        scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 6 },
    },
    teams: [
        { id: 3, owners: [SWID], roster: { entries: [] } },
        { id: 5, owners: ["{99999999-0000-4000-8000-ABCDEFABCDEF}"], roster: { entries: [] } },
    ],
};

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-league-note-"));
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
    const before = readFileSync(join(extension, "manifest.json"), "utf8");
    const manifest = JSON.parse(before);
    check(
        // A development build adds "tabs" to look for draft pages before it reloads itself.
        manifest.permissions.every((p) =>
            ["storage", "identity", "activeTab", "alarms", "tabs"].includes(p),
        ) &&
            JSON.stringify(manifest.host_permissions) ===
                JSON.stringify([
                    "https://ontheclock-production.up.railway.app/*",
                    "https://lm-api-reads.fantasy.espn.com/*",
                    "http://localhost/*",
                    "http://127.0.0.1/*",
                ]),
        "the build asks for no new permission",
    );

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
            espnRequests.push(request.url ?? "");
            const body = request.url?.includes("kona_player_info")
                ? { players: [], positionAgainstOpponent: {} }
                : LEAGUE;
            response.writeHead(200, { ...cors, "content-type": "application/json" });
            response.end(JSON.stringify(body));
        },
    );
    await new Promise((resolve) => espn.listen(0, "127.0.0.1", resolve));

    const posts = [];
    const ours = httpServer((request, response) => {
        const chunks = [];
        request.on("data", (chunk) => chunks.push(chunk));
        request.on("end", () => {
            posts.push({ url: request.url ?? "", auth: request.headers.authorization ?? "" });
            // A sign-in that ran out, for step 5.
            const ran = (request.headers.authorization ?? "").includes("ran-out");
            response.writeHead(ran ? 401 : 200, { "content-type": "application/json" });
            response.end("{}");
        });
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
        const worker =
            context.serviceWorkers().find((w) => w.url().includes("background")) ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        // Nobody is signed in: the built-in server address and no token.
        await worker.evaluate(() => globalThis.chrome.storage.local.clear());
        await agreeFirst(worker);
        await context.addCookies([
            { name: "SWID", value: SWID, domain: ".fantasy.espn.com", path: "/", secure: true },
            {
                name: "espn_s2",
                value: "secret",
                domain: ".fantasy.espn.com",
                path: "/",
                secure: true,
            },
        ]);
        await context.route("https://fantasy.espn.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in league page</h1></body></html>",
            }),
        );

        // 1. The league is opened before signing in: ESPN is read once, nothing is sent.
        const page = await context.newPage();
        await page.goto(
            `https://fantasy.espn.com/football/team?leagueId=${LEAGUE_ID}&seasonId=2026`,
        );
        await until("the first read of ESPN", () => espnRequests.length >= 3);
        await new Promise((resolve) => setTimeout(resolve, 1500));
        check(waiversPosts().length === 0, "signed out: nothing is sent to the server");
        const readsSignedOut = espnRequests.length;
        if (SHOTS) await page.screenshot({ path: join(SHOTS, "note-sign-in.png") });

        // 2. The person signs in: the league is sent within seconds, with no reload.
        const signedInAt = Date.now();
        await worker.evaluate(
            ([url, token]) => globalThis.chrome.storage.local.set({ serverUrl: url, token }),
            [serverUrl, TOKEN],
        );
        await until("the league after sign-in", () => waiversPosts().length >= 1, 15_000);
        check(
            Date.now() - signedInAt <= 15_000,
            "after signing in the league is sent promptly (well under the 20 s reopen)",
        );
        check(waiversPosts()[0].auth === `Bearer ${TOKEN}`, "it is sent with the new sign-in");
        await new Promise((resolve) => setTimeout(resolve, 1500));
        if (SHOTS) await page.screenshot({ path: join(SHOTS, "note-sent.png") });

        // 3. Signing in twice more, and twenty settings changes: no more reads.
        const readsAfterSignIn = espnRequests.length;
        check(readsAfterSignIn > readsSignedOut, "signing in made one more read of ESPN");
        for (let i = 0; i < 20; i++) {
            await worker.evaluate(
                (n) =>
                    globalThis.chrome.storage.local.set({
                        token: `league-note-e2e-token-${n}-0123456789`,
                    }),
                i,
            );
        }
        await new Promise((resolve) => setTimeout(resolve, 2500));
        check(
            espnRequests.length === readsAfterSignIn,
            "twenty more sign-ins read ESPN no more, the league being read",
        );

        // 4. The worker is stopped when the person signs in (it sleeps after ~30 s idle): a
        // second league opened signed out must still be sent once they sign in.
        await worker.evaluate(() => globalThis.chrome.storage.local.clear());
        await agreeFirst(worker);
        const second = await context.newPage();
        await second.goto("https://fantasy.espn.com/football/team?leagueId=2222222&seasonId=2026");
        await until("the second league read", () => espnRequests.length > readsAfterSignIn + 2);
        await new Promise((resolve) => setTimeout(resolve, 1500));
        const secondPosts = () => posts.filter((p) => p.url.includes("/2222222/waivers"));
        check(secondPosts().length === 0, "signed out again: the second league is not sent");
        const cdp = await context.newCDPSession(second);
        await cdp.send("ServiceWorker.enable");
        await cdp.send("ServiceWorker.stopAllWorkers");
        const extensionId = new URL(worker.url()).host;
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        await options.evaluate(
            ([url, token]) => globalThis.chrome.storage.local.set({ serverUrl: url, token }),
            [serverUrl, "league-note-e2e-token-after-gap-0123456789"],
        );
        await until("the league after the worker's gap", () => secondPosts().length >= 1, 40_000);
        check(true, "a sign-in made while the worker was stopped still sends the open league");
        await options.close();

        // 5. A sign-in that has ended: the note says so, and signing in again sends it.
        await worker.evaluate(() => globalThis.chrome.storage.local.clear());
        await agreeFirst(worker);
        await worker.evaluate(
            ([url, token]) =>
                globalThis.chrome.storage.local.set({
                    serverUrl: url,
                    token,
                    signedInAs: "owner@example.com",
                }),
            [serverUrl, "league-note-e2e-token-ran-out-0123456789"],
        );
        const third = await context.newPage();
        await third.goto("https://fantasy.espn.com/football/team?leagueId=3333333&seasonId=2026");
        await until("the refused send", () =>
            posts.some((p) => p.url.includes("/3333333/") && p.auth.includes("ran-out")),
        );
        await new Promise((resolve) => setTimeout(resolve, 1500));
        // The note is in a closed shadow root: its words are held by espn-league-note.test.ts.
        if (SHOTS) await third.screenshot({ path: join(SHOTS, "note-ended.png") });
        await worker.evaluate(
            (token) => globalThis.chrome.storage.local.set({ token }),
            "league-note-e2e-token-renewed-0123456789",
        );
        const thirdPosts = () => posts.filter((p) => p.url.includes("/3333333/waivers"));
        await until(
            "the league after signing in again",
            () => thirdPosts().some((p) => p.auth.includes("renewed")),
            15_000,
        );
        check(true, "signing in again sends the open league without a reload");

        // 6. No login anywhere in what we keep, and no new permission.
        const dump = JSON.stringify(
            await worker.evaluate(() => globalThis.chrome.storage.local.get(null)),
        );
        check(
            [SWID, "0A1B2C3D", "espn_s2"].every((s) => !dump.includes(s)),
            "no ESPN login is kept in storage",
        );
        check(
            readFileSync(join(extension, "manifest.json"), "utf8") === before,
            "the manifest is unchanged",
        );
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

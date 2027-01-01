// Nothing before the person agrees (#1270, src/extension/consent.ts), in a real Chromium:
//
//   npm run build:extension && node tests/e2e/consent.e2e.mjs
//
// A sign-in is kept from the version before, and an ESPN league page, an ESPN draft room
// and a Sleeper draft are opened. Until "Agree and continue" is pressed, Handcuff's
// stand-in server hears nothing but its health and sign-in questions and ESPN's stand-in
// is not read. After it, both work with no reload; "Withdraw agreement" stops them again.
// Nothing reaches the internet; every wait has a limit and the run is cut off after four
// minutes.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as httpServer } from "node:http";
import { createServer as httpsServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 45_000;
const HOST = "lm-api-reads.fantasy.espn.com";
const SWID = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const TOKEN = "consent-e2e-token-0123456789";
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

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function until(what, test, ms = WAIT) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
        if (test()) return;
        await sleep(100);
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
    teams: [{ id: 3, owners: [SWID], roster: { entries: [] } }],
};

/** ESPN's league reads, over HTTPS with a throwaway certificate; `reads` counts them. */
function standInEspn(work, reads) {
    execFileSync(
        "openssl",
        [
            ...["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"],
            ...["-subj", `/CN=${HOST}`, "-keyout", join(work, "key.pem")],
            ...["-out", join(work, "cert.pem")],
        ],
        { stdio: "ignore" },
    );
    return httpsServer(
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
            reads.push(request.url ?? "");
            const body = request.url?.includes("kona_player_info")
                ? { players: [], positionAgainstOpponent: {} }
                : LEAGUE;
            response.writeHead(200, { ...cors, "content-type": "application/json" });
            response.end(JSON.stringify(body));
        },
    );
}

/** Handcuff's server; `heard` lists every address asked for, channels included. */
function standInServer(heard) {
    const server = httpServer((request, response) => {
        heard.push(request.url ?? "");
        request.resume();
        request.on("end", () => {
            response.writeHead(200, {
                "content-type": "application/json",
                "access-control-allow-origin": "*",
                "access-control-allow-headers": "authorization, content-type",
            });
            response.end("{}");
        });
    });
    server.on("upgrade", (request, socket) => {
        heard.push(request.url ?? "");
        socket.destroy();
    });
    return server;
}

const listen = (server) =>
    new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server.address().port)));

async function launch(work, espnPort) {
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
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
            `--host-resolver-rules=MAP ${HOST} 127.0.0.1:${espnPort}`,
            "--ignore-certificate-errors",
            "--no-proxy-server",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessChecks",
        ],
    });
    context.setDefaultTimeout(WAIT);
    await context.addCookies(
        [
            ["SWID", SWID],
            ["espn_s2", "secret"],
        ].map(([name, value]) => ({
            name,
            value,
            domain: ".fantasy.espn.com",
            path: "/",
            secure: true,
        })),
    );
    const standIn = (route) =>
        route.fulfill({
            contentType: "text/html",
            body: "<!doctype html><html><body><h1>A stand-in page</h1></body></html>",
        });
    await context.route("https://fantasy.espn.com/**", standIn);
    await context.route("https://sleeper.com/**", standIn);
    await context.route("https://api.sleeper.app/**", (route) =>
        route.fulfill({ contentType: "application/json", body: "[]" }),
    );
    return context;
}

const OPEN_QUESTIONS = ["/healthz", "/auth/me"];

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-consent-"));
    const reads = [];
    const heard = [];
    const espn = standInEspn(work, reads);
    const ours = standInServer(heard);
    const context = await launch(work, await listen(espn));
    const serverUrl = `http://127.0.0.1:${await listen(ours)}`;
    const sent = () => heard.filter((url) => !OPEN_QUESTIONS.includes(url));
    const has = (part) => () => sent().some((url) => url.includes(part));
    try {
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        // The sign-in an earlier version kept: no agreement beside it.
        await worker.evaluate(
            ([url, token]) =>
                globalThis.chrome.storage.local.set({
                    serverUrl: url,
                    token,
                    signedInAs: "sam@example.test",
                }),
            [serverUrl, TOKEN],
        );

        const league = await context.newPage();
        await league.goto(
            `https://fantasy.espn.com/football/team?leagueId=${LEAGUE_ID}&seasonId=2026`,
        );
        const room = await context.newPage();
        await room.goto(
            `https://fantasy.espn.com/football/draft?leagueId=${LEAGUE_ID}&seasonId=2026&teamId=3`,
        );
        await room.getByText("One step left: see what it reads and agree.").waitFor();
        const sleeper = await context.newPage();
        await sleeper.goto("https://sleeper.com/draft/nfl/123456789012345678");
        const settings = await context.newPage();
        await settings.goto(`chrome-extension://${extensionId}/options.html`);
        await settings.getByRole("heading", { name: "What it reads" }).waitFor();
        await sleep(5_000);
        check(reads.length === 0, `before agreeing ESPN is not read (${reads.length})`);
        check(
            sent().length === 0,
            `before agreeing the server is sent nothing (${JSON.stringify(sent())})`,
        );
        if (SHOTS) await league.screenshot({ path: join(SHOTS, "consent-league.png") });
        if (SHOTS) await room.screenshot({ path: join(SHOTS, "consent-room.png") });
        if (SHOTS) await sleeper.screenshot({ path: join(SHOTS, "consent-sleeper.png") });

        await settings.getByRole("button", { name: "Agree and continue" }).click();
        await until("the league after agreeing", has(`/espn/leagues/${LEAGUE_ID}/waivers`));
        await until("the ESPN draft after agreeing", has("/api/v1/espn/feeds"));
        await until("the Sleeper draft after agreeing", has("123456789012345678"));
        check(true, "after agreeing the league page and both drafts work with no reload");

        await settings.getByRole("button", { name: "Withdraw agreement" }).click();
        await settings.getByRole("heading", { name: "What it reads" }).waitFor();
        await sleep(2_000);
        const [readsThen, sentThen] = [reads.length, sent().length];
        const again = await context.newPage();
        await again.goto(`https://fantasy.espn.com/football/team?leagueId=2222222&seasonId=2026`);
        await sleep(5_000);
        check(
            reads.length === readsThen && sent().length === sentThen,
            `after withdrawing nothing more is read or sent (${JSON.stringify(sent().slice(sentThen))})`,
        );

        // An old note still on ESPN's page asks for a sign-in while the settings page is open.
        const askedThen = sent().length;
        await settings.evaluate(() =>
            globalThis.chrome.storage.session.set({ pageHint: "sign-in" }),
        );
        await sleep(3_000);
        check(
            sent().length === askedThen,
            `the sign-in hint sends nothing before agreeing (${JSON.stringify(sent().slice(askedThen))})`,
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

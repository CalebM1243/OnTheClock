// The Chrome Web Store version (#1271), in a real Chromium, followed as the listing's
// test instructions say in a fresh profile:
//
//   node tests/e2e/store-version.e2e.mjs      (it makes its own store build)
//
// Handcuff's own server is stood in for over HTTPS, with a stand-in for Google's sign-in
// behind it. A first install asks for agreement; signing in with Google and pasting an
// access key both work; the settings page takes no server address; a Sleeper mock draft
// opens the panel. Nothing reaches the internet; every wait has a limit and the run is
// cut off after four minutes.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 45_000;
const HOST = "ontheclock-production.up.railway.app";
const SESSION = `ots_${"e2e".repeat(14)}x`;
const KEY = "otc_review-key-e2e-0123456789";
const EMAIL = "reviewer@example.test";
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
        if (test()) return;
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    throw new Error(`e2e: gave up waiting for ${what}`);
}

/** Handcuff's server, with Google's part of the sign-in done in one redirect. */
function standIn(work, heard) {
    execFileSync(
        "openssl",
        [
            ...["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"],
            ...["-subj", `/CN=${HOST}`, "-keyout", join(work, "key.pem")],
            ...["-out", join(work, "cert.pem")],
        ],
        { stdio: "ignore" },
    );
    const tls = {
        key: readFileSync(join(work, "key.pem")),
        cert: readFileSync(join(work, "cert.pem")),
    };
    const server = createServer(tls, (request, response) => {
        const url = new URL(request.url ?? "/", `https://${HOST}`);
        const auth = request.headers.authorization ?? "";
        heard.push({ path: url.pathname, auth });
        request.resume();
        const answer = (status, body) => {
            response.writeHead(status, {
                "content-type": "application/json",
                "access-control-allow-origin": "*",
                "access-control-allow-headers": "authorization, content-type",
            });
            response.end(JSON.stringify(body));
        };
        if (url.pathname === "/auth/google/start") {
            const back = new URL(url.searchParams.get("redirect_uri") ?? "");
            back.searchParams.set("code", "one-use-code");
            back.searchParams.set("state", url.searchParams.get("state") ?? "");
            response.writeHead(302, { location: back.toString() }).end();
        } else if (url.pathname === "/auth/me") answer(200, { google: true, signedIn: false });
        else if (url.pathname === "/auth/extension/token")
            answer(200, { token: SESSION, email: EMAIL });
        else if (url.pathname === "/api/v1/access") {
            const who = auth === `Bearer ${SESSION}` ? EMAIL : "review key";
            const ok = [`Bearer ${SESSION}`, `Bearer ${KEY}`].includes(auth);
            answer(ok ? 200 : 401, ok ? { account: who } : { detail: "no" });
        } else answer(200, {});
    });
    return server;
}

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-store-"));
    const extension = join(root, "dist/e2e-webstore");
    execFileSync(
        process.execPath,
        ["scripts/build-extension.mjs", "--webstore", "--out", "dist/e2e-webstore"],
        { cwd: root, stdio: "ignore", timeout: 120_000 },
    );
    const manifest = JSON.parse(readFileSync(join(extension, "manifest.json"), "utf8"));
    check(
        JSON.stringify(manifest.optional_host_permissions) ===
            JSON.stringify([
                "https://lm-api-reads.fantasy.espn.com/*",
                "https://lm-api-writes.fantasy.espn.com/*",
            ]),
        "the store version can never ask for any website",
    );
    const heard = [];
    const server = standIn(work, heard);
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const profile = join(work, "profile");
    mkdirSync(join(profile, "Default"), { recursive: true });
    writeFileSync(
        join(profile, "Default", "Preferences"),
        JSON.stringify({ extensions: { ui: { developer_mode: true } } }),
    );
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        viewport: { width: 1280, height: 800 },
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [
            `--disable-extensions-except=${extension}`,
            `--load-extension=${extension}`,
            `--host-resolver-rules=MAP ${HOST} 127.0.0.1:${server.address().port}`,
            "--ignore-certificate-errors",
            "--no-proxy-server",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessChecks",
        ],
    });
    context.setDefaultTimeout(WAIT);
    try {
        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in mock draft</h1></body></html>",
            }),
        );
        await context.route("https://api.sleeper.app/**", (route) =>
            route.fulfill({ contentType: "application/json", body: "[]" }),
        );
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        const page = await context.newPage();
        await page.goto(`chrome-extension://${extensionId}/options.html`);
        await page.getByRole("button", { name: "Agree and continue" }).click();

        await page.getByRole("button", { name: "Sign in with Google" }).click();
        await page.getByText(`Ready, ${EMAIL}.`, { exact: false }).waitFor();
        check(true, "signing in with Google works");

        await page.locator("#advanced-title").click();
        check(
            (await page.locator("#advanced-title").textContent()) === "I have an access key" &&
                (await page.locator("#serverUrl").count()) === 0 &&
                (await page.locator("#test").count()) === 0,
            "the fold takes an access key only: no server address, no Test",
        );
        await page.getByRole("button", { name: "Sign out" }).click();
        await page.getByText("Signed out.").waitFor();
        await page.locator("#token").fill(KEY);
        await page.locator("#save").click();
        await page.getByText("Ready, review key.", { exact: false }).waitFor();
        check(true, "pasting an access key works");
        if (SHOTS)
            await page.screenshot({ path: join(SHOTS, "store-settings.png"), fullPage: true });

        const draft = await context.newPage();
        await draft.goto("https://sleeper.com/draft/nfl/123456789012345678");
        await until("the draft's board asked for with the key", () =>
            heard.some((h) => h.path.includes("123456789012345678")),
        );
        check(true, "a Sleeper mock draft is followed");
        if (SHOTS) await draft.screenshot({ path: join(SHOTS, "store-draft.png") });
    } finally {
        await context.close();
        server.close();
        rmSync(work, { recursive: true, force: true });
        rmSync(extension, { recursive: true, force: true });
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

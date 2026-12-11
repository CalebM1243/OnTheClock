// The built extension in a real Chromium, end to end: the content script on a
// (stand-in) Sleeper draft page, the background worker, a websocket to a (stand-in)
// server that sends what the backend's channel really sent, and the panel on the page.
//
//   npm run build:extension && npm run test:e2e
//
// Nothing here reaches the internet: sleeper.com is answered by the test, and the
// server is a few lines of Node on 127.0.0.1. Every wait has a limit, and the whole
// run is stopped after two minutes whatever happens.
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const extension = join(root, "dist/extension");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const TOKEN = "e2e-token-0123456789";
const WAIT = 20_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

/** One websocket text frame, server to client (never masked). */
function frame(text) {
    const data = Buffer.from(text);
    let head;
    if (data.length < 126) {
        head = Buffer.from([0x81, data.length]);
    } else if (data.length < 65536) {
        head = Buffer.alloc(4);
        head[0] = 0x81;
        head[1] = 126;
        head.writeUInt16BE(data.length, 2);
    } else {
        head = Buffer.alloc(10);
        head[0] = 0x81;
        head[1] = 127;
        head.writeBigUInt64BE(BigInt(data.length), 2);
    }
    return Buffer.concat([head, data]);
}

/** The client's first frame as text (short and masked, as a hello always is). */
function firstFrameText(buffer) {
    const length = buffer[1] & 127;
    if (length >= 126) throw new Error("the hello was longer than expected");
    const mask = buffer.subarray(2, 6);
    const body = buffer.subarray(6, 6 + length);
    return Buffer.from(body.map((byte, i) => byte ^ mask[i % 4])).toString("utf8");
}

const hellos = [];
const server = createServer((request, response) => {
    response.writeHead(request.url === "/healthz" ? 200 : 404, {
        "content-type": "application/json",
    });
    response.end("{}");
});
server.on("upgrade", (request, socket) => {
    const accept = createHash("sha1")
        .update(`${request.headers["sec-websocket-key"]}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`)
        .digest("base64");
    socket.write(
        "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
            `Sec-WebSocket-Accept: ${accept}\r\n\r\n`,
    );
    socket.once("data", (buffer) => {
        hellos.push({ path: request.url, hello: JSON.parse(firstFrameText(buffer)) });
        for (const message of recorded) socket.write(frame(JSON.stringify(message)));
    });
    socket.on("error", () => undefined);
});

async function main() {
    check(existsSync(join(extension, "manifest.json")), "the extension has been built");
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-e2e-"));
    const executablePath = process.env.OTC_CHROMIUM;
    const context = await chromium.launchPersistentContext(profile, {
        // The full Chromium's headless mode: the old headless shell loads no extensions.
        channel: "chromium",
        headless: true,
        ...(executablePath ? { executablePath } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 1440, height: 900 },
    });
    context.setDefaultTimeout(WAIT);
    try {
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        check(extensionId.length > 0, "the background worker started");

        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        const page = await context.newPage();
        const pageErrors = [];
        page.on("pageerror", (error) => pageErrors.push(String(error)));
        const overlay = page.locator("#ontheclock-overlay");

        // Not a draft page: the extension adds nothing.
        await page.goto("https://sleeper.com/leagues/1");
        await page.waitForTimeout(1500);
        check((await overlay.count()) === 0, "nothing is added to a page that is not a draft");

        // A draft page before the extension is set up: the panel says so.
        await page.goto("https://sleeper.com/draft/nfl/123");
        await overlay.getByText("No server has been set up yet.").waitFor();
        check(hellos.length === 0, "without settings it connects nowhere");

        // Set it up through the settings page, as a person would.
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        await options.fill("#serverUrl", `${serverUrl}/`);
        await options.fill("#token", TOKEN);
        await options.click("#test");
        await options.getByText("The server answered.").waitFor();
        await options.click("#save");
        await options.getByText("Saved.", { exact: false }).waitFor();
        check(true, "the settings page tests and saves a server");
        await options.close();

        // The open draft page picks the new settings up by itself.
        await overlay.getByText("Which team is yours?").waitFor();
        check(
            hellos.length === 1 &&
                hellos[0].path === "/api/v1/sleeper/drafts/123/channel" &&
                JSON.stringify(hellos[0].hello) === JSON.stringify({ token: TOKEN }),
            "it asks the server for the draft's board, with the token in the hello",
        );

        // Choose the second team (the recorded messages are for it).
        await overlay.locator(".otc-picker button").nth(1).click();
        await overlay.getByText("You're on the clock").waitFor();
        await overlay.getByText("Best pick now").waitFor();
        await overlay.getByText("Player 2").first().waitFor();
        const second = hellos.at(-1)?.hello;
        check(
            hellos.length === 2 &&
                second.slot === 2 &&
                second.advice === true &&
                second.token === TOKEN,
            "choosing a team asks for its predictions and advice",
        );

        await overlay.getByRole("tab", { name: "Who lasts" }).click();
        await overlay
            .getByRole("table", { name: "Chance each player is still available" })
            .waitFor();
        await overlay.getByRole("tab", { name: "Opponents" }).click();
        await overlay.getByText("Team 1").first().waitFor();
        check(true, "the three views show");

        // The token is nowhere in the page.
        const html = await page.content();
        const shadow = await overlay.evaluate((host) => host.shadowRoot?.textContent ?? "");
        check(!html.includes(TOKEN) && !shadow.includes(TOKEN), "the token is not in the page");

        // Folding away, and the choice being remembered across a reload.
        await overlay.getByRole("button", { name: "Collapse panel" }).click();
        await overlay.locator(".otc-pill").waitFor();
        await page.reload();
        await overlay.locator(".otc-pill").waitFor();
        await overlay.locator(".otc-pill").click();
        await overlay.getByText("You're on the clock").waitFor();
        check(hellos.at(-1)?.hello.slot === 2, "the team and the folded panel are remembered");

        // Leaving the draft takes the panel away.
        await page.evaluate(() => history.pushState({}, "", "/leagues/1"));
        await overlay.waitFor({ state: "detached" });
        check(true, "the panel goes when the page leaves the draft");

        check(
            pageErrors.length === 0,
            `no errors in the page (${pageErrors.join("; ") || "none"})`,
        );
    } finally {
        await context.close();
        server.close();
        rmSync(profile, { recursive: true, force: true });
    }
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

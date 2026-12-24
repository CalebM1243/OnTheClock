/* global fetch, AbortSignal */
// What the Sleeper rehearsal (rehearsal.mjs) and the nightly live check (live.mjs)
// share: this commit's server run on this machine, the built extension in a real
// Chromium set to it, and our board as the server has it.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { agreeFirst } from "../e2e/agreed.mjs";
import { scrub } from "../espn-live/checks.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const backend = join(root, "..", "backend");
export const EXTENSION = join(root, "dist/extension");

function freePort() {
    return new Promise((resolve, reject) => {
        const probe = createServer();
        probe.once("error", reject);
        probe.listen(0, "127.0.0.1", () => {
            const { port } = probe.address();
            probe.close(() => resolve(port));
        });
    });
}

/**
 * Start this commit's server (backend/tests/sleeper_live/serve.py) reading Sleeper at
 * `sleeper` (the stand-in's address, or "live"), and wait for /healthz. Its log goes to
 * `logFile`, scrubbed of `secrets`. Returns the server's address and its process.
 */
export async function startServer({ sleeper, token, logFile, secrets }) {
    const port = await freePort();
    writeFileSync(logFile, "");
    const child = spawn(
        "uv",
        ["run", "--frozen", "python", "-m", "tests.sleeper_live.serve", String(port), sleeper],
        {
            cwd: backend,
            env: { ...process.env, OTC_LIVE_TOKEN: token },
            stdio: ["ignore", "pipe", "pipe"],
        },
    );
    const lines = [];
    const keep = (chunk) => {
        lines.push(String(chunk));
        writeFileSync(logFile, scrub(lines.join("").slice(-200_000), secrets));
    };
    child.stdout.on("data", keep);
    child.stderr.on("data", keep);
    const base = `http://127.0.0.1:${port}`;
    for (let i = 0; i < 240; i += 1) {
        if (child.exitCode !== null)
            throw new Error(`the server stopped: ${lines.join("").slice(-500)}`);
        try {
            if ((await fetch(`${base}/healthz`, { signal: AbortSignal.timeout(1000) })).ok)
                return { base, child };
        } catch {
            // not up yet
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
    }
    child.kill("SIGKILL");
    throw new Error("the server did not answer /healthz within 2 minutes");
}

/** The built extension in a fresh profile (kept out of the uploaded results). */
export async function launchBrowser(chromium) {
    if (!existsSync(join(EXTENSION, "manifest.json")))
        throw new Error("build the extension first (npm run build:extension)");
    const profile = mkdtempSync(join(tmpdir(), "otc-sleeper-profile-"));
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [`--disable-extensions-except=${EXTENSION}`, `--load-extension=${EXTENSION}`],
        viewport: { width: 1600, height: 900 },
    });
    context.setDefaultTimeout(30_000);
    return context;
}

/** Set the extension to our server, as a person does on its settings page. (The ESPN
 * test fills that page in; here the settings are set directly, since a first
 * install's welcome tab races that page.) */
export async function configureExtension(context, serverBase, token) {
    const worker =
        context.serviceWorkers()[0] ??
        (await context.waitForEvent("serviceworker", { timeout: 20_000 }));
    await worker.evaluate(
        ([serverUrl, key]) => globalThis.chrome.storage.local.set({ serverUrl, token: key }),
        [serverBase, token],
    );
    await agreeFirst(worker);
}

/** Our board as the server has it: `{status, feed, picks}`, or null when it didn't answer. */
export async function ourBoard(base, draftId, token) {
    try {
        const answer = await fetch(`${base}/api/v1/sleeper/drafts/${draftId}/live`, {
            headers: { authorization: `Bearer ${token}` },
            signal: AbortSignal.timeout(10_000),
        });
        if (!answer.ok) return { status: answer.status, feed: null, picks: [] };
        const live = await answer.json();
        return {
            status: 200,
            feed: live.feed,
            picks: live.snapshot.picks.map((p) => ({
                pickNo: p.pickNo,
                name: p.player.name,
                position: p.player.position,
                slot: p.draftSlot,
                amount: p.auctionAmount ?? null,
            })),
        };
    } catch {
        return null;
    }
}

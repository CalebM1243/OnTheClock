// Which pages open without an account (issue #2642): every page is loaded signed out, and
// its page.json's "open" must say what happened. Everything marks the open ones.
//
//   npm run build:dashboard && node tests/e2e/open-pages.e2e.mjs
//
// The server is made up and refuses what the real one refuses someone signed out
// (backend/tests/unit/test_route_auth.py's PUBLIC). Nothing reaches the internet.
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { readPages } from "../../scripts/pages.mjs";
import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const site = mkdtempSync(join(tmpdir(), "otc-open-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");
const server = await serve(site);
const address = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();

/** What the real server answers someone signed out. */
const PUBLIC = /\/api\/v1\/(draft-class|milestones|handcuffs|problems|recaps|grade|try)\b/;
/** A closed answer a page shows its own content without: only a part of it is the person's. */
const WITHOUT = { strategies: /\/api\/v1\/rewind\b/, problem: /\/api\/v1\/access\b/ };

const context = await browser.newContext(PHONE);
await context.route(/^(?!http:\/\/127\.0\.0\.1)/, (route) => route.abort());
await context.route("**/auth/me", (route) =>
    route.fulfill({ json: { google: true, signedIn: false, email: null } }),
);
await context.route("**/api/**", (route) => {
    const url = route.request().url();
    if (url.endsWith("/api/v1/page-errors")) return route.fulfill({ status: 204 });
    if (PUBLIC.test(url)) return route.fulfill({ status: 503, json: { detail: "down" } });
    return route.fulfill({ status: 401, json: { detail: "Missing or wrong API key." } });
});

/** Whether the page turns a signed-out visitor away, as a whole or from what it is for. */
async function opens(facts) {
    const page = await context.newPage();
    let refused = false;
    page.on("response", (response) => {
        const url = response.url();
        if (response.status() === 401 && !WITHOUT[facts.folder]?.test(url)) refused = true;
    });
    await page.goto(`${address}${facts.address}`, { waitUntil: "networkidle", timeout: WAIT });
    const asked = await page.evaluate(
        () =>
            globalThis.document.querySelector(".ots-gate, #app a[href^='/auth/google']") !== null ||
            globalThis.document.body.innerText.includes("Choose your league first"),
    );
    await page.close();
    return !refused && !asked;
}

const wrong = [];
for (const facts of readPages()) {
    const open = await opens(facts);
    if (open !== (facts.open === true))
        wrong.push(`${facts.address} ${open ? "opens" : "asks for an account"} signed out`);
}
check(wrong.length === 0, `page.json's "open" is right for every page: ${wrong.join("; ")}`);

await browser.close();
server.close();
clearTimeout(watchdog);

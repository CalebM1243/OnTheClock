// The plain pages' header is the app's (#1591), in Chromium at 1366 and 390 px: the logo,
// every menu link and the light and dark switch sit where Draft has them, within 1 px, the title starts at
// the other pages' height, and the guide, privacy and terms pages read with scripts off.
//
//   npm run build:dashboard && node tests/e2e/site-chrome.e2e.mjs [folder for pictures]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const out = process.argv[2];
if (out !== undefined) mkdirSync(out, { recursive: true });
const PLAIN = ["/guide/", "/privacy/", "/terms/"];
const DEVICES = {
    laptop: { viewport: { width: 1366, height: 800 } },
    phone: { viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true },
};
// The mark, not the name: on a phone the Draft page says "Draft" beside it.
const PARTS = [".ots-header .ot-brand svg", ".ot-sitenav a", ".ot-theme-toggle", ".ot-bar a"];

const places = (page) =>
    page.evaluate(
        (parts) =>
            parts.flatMap((part) =>
                [...globalThis.document.querySelectorAll(part)]
                    .filter((e) => e.getClientRects().length > 0)
                    .map((e) => {
                        const box = e.getBoundingClientRect();
                        const name = e.matches("button") ? "switch" : e.textContent.trim();
                        return { name: `${part} ${name}`, x: box.x, y: box.y, w: box.width };
                    }),
            ),
        PARTS,
    );

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
try {
    for (const [device, options] of Object.entries(DEVICES)) {
        for (const scheme of ["dark", "light"]) {
            const context = await browser.newContext({ ...options, colorScheme: scheme });
            const page = await context.newPage();
            await page.route("**/auth/me", (route) =>
                route.fulfill({ json: { google: true, signedIn: true, email: "a@example.com" } }),
            );
            await page.route("**/api/**", (route) => route.fulfill({ status: 404, json: {} }));
            // Someone who has signed in: the Draft page, not the front page.
            await context.addInitScript(() =>
                globalThis.localStorage.setItem("ontheclock.front.signedin.v1", "1"),
            );
            const read = async (path) => {
                await page.goto(`${base}${path}`, { waitUntil: "load" });
                await page.locator(".ot-brand").first().waitFor();
                await page.evaluate(() => globalThis.document.fonts.ready);
                if (out !== undefined)
                    await page.screenshot({
                        path: join(
                            out,
                            `${path.replaceAll("/", "") || "draft"}-${device}-${scheme}.png`,
                        ),
                    });
                const title = await page
                    .locator("h1")
                    .first()
                    .evaluate((e) => e.getBoundingClientRect().y);
                return { parts: await places(page), title };
            };
            const { parts: draft } = await read("/");
            // A page with its title on screen: on a phone the header says "Draft" for that page.
            const { title } = await read("/problem/");
            for (const path of PLAIN) {
                const { parts: found, title: at } = await read(path);
                check(
                    Math.abs(at - title) <= 1,
                    `${device} ${scheme} ${path}: the title at the other pages' height (${at}, ${title})`,
                );
                const off = draft.filter((want) => {
                    const have = found.find((one) => one.name === want.name);
                    return (
                        have === undefined ||
                        ["x", "y", "w"].some((side) => Math.abs(have[side] - want[side]) > 1)
                    );
                });
                check(
                    off.length === 0 && found.length === draft.length,
                    `${device} ${scheme} ${path}: header as on Draft (${draft.length} parts)${off.length === 0 ? "" : ` ${JSON.stringify({ off, found })}`}`,
                );
                check(
                    await page.evaluate(
                        () =>
                            globalThis.document.documentElement.scrollWidth <=
                            globalThis.innerWidth,
                    ),
                    `${device} ${scheme} ${path}: no wider than the screen`,
                );
            }
            await context.close();
        }
    }
    const still = await browser.newContext({ ...DEVICES.phone, javaScriptEnabled: false });
    const page = await still.newPage();
    for (const path of PLAIN) {
        await page.goto(`${base}${path}`, { waitUntil: "load" });
        check(await page.locator("main h1").isVisible(), `${path}: reads without script`);
        check((await page.locator(".ot-bar a").count()) === 5, `${path}: the bar without script`);
    }
    await still.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}

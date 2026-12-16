// TEMPORARY probe (issue #309): can a signed-out headless Chromium on a GitHub runner
// open ESPN's mock draft lobby and join a room? Prints what it sees; saves screenshots.
import { mkdirSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";

const out = process.env.OUT ?? "probe-out";
mkdirSync(out, { recursive: true });
setTimeout(() => { console.error("probe: watchdog"); process.exit(2); }, 8 * 60_000);
const log = (...a) => console.log("probe:", ...a);

const browser = await chromium.launch({ channel: "chromium", headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(30_000);
const sockets = [];
page.on("websocket", (ws) => { sockets.push(ws.url().split("?")[0]); ws.on("framereceived", (f) => { if (sockets.length < 400 && typeof f.payload === "string") sockets.push("  < " + f.payload.slice(0, 80)); }); });
async function snap(name) {
    await page.screenshot({ path: `${out}/${name}.png` }).catch(() => {});
    const text = await page.evaluate(() => document.body?.innerText ?? "").catch((e) => String(e));
    writeFileSync(`${out}/${name}.txt`, text);
    log(name, page.url(), "\n" + text.slice(0, 1500).replace(/\n+/g, " | "));
}
try {
    const r = await page.goto("https://fantasy.espn.com/football/mockdraftlobby", { waitUntil: "domcontentloaded" });
    log("lobby status", r?.status());
    await page.waitForTimeout(12_000);
    await snap("1-lobby");
    const links = await page.$$eval("a,button", (els) => els.map((e) => `${e.tagName} ${(e.innerText || "").trim().slice(0, 40)} ${e.getAttribute("href") ?? ""}`).filter((s) => /join|draft|sign|log/i.test(s)).slice(0, 60));
    log("links\n" + links.join("\n"));
    const join = page.locator("button, a").filter({ hasText: /^Join/i }).first();
    if (await join.count()) {
        await join.click();
        await page.waitForTimeout(10_000);
        await snap("2-after-join");
        const enter = page.locator("a").filter({ hasText: /Enter The Draft/i }).first();
        if (await enter.count()) {
            log("enter href", await enter.getAttribute("href"));
            await enter.click();
            await page.waitForTimeout(25_000);
            await snap("3-draft");
        }
    } else log("no Join button");
    const frames = page.frames().map((f) => f.url()).filter((u) => u && u !== "about:blank");
    log("frames", frames.slice(0, 20).join("\n"));
} catch (e) {
    log("error", String(e));
    await snap("x-error");
} finally {
    log("sockets\n" + sockets.slice(0, 120).join("\n"));
    await browser.close();
}

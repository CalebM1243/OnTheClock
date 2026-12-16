// TEMPORARY probe (removed before review): what a signed-out runner can reach on Sleeper.
import { chromium } from "playwright-core";
const ids = (process.env.DRAFTS ?? "").split(",").filter(Boolean);
const out = (...a) => console.log(...a);
for (const path of ["/state/nfl", ...ids.flatMap((id) => [`/draft/${id}`, `/draft/${id}/picks`])]) {
    try {
        const r = await fetch(`https://api.sleeper.app/v1${path}`, { headers: { origin: "https://sleeper.com" } });
        const t = await r.text();
        out("API", path, r.status, r.headers.get("access-control-allow-origin"), t.length, t.slice(0, 300).replace(/"\d{15,}"/g, '"<id>"'));
    } catch (e) { out("API", path, "ERR", String(e)); }
}
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage();
const frames = [];
page.on("websocket", (ws) => {
    out("WS open", ws.url().replace(/token=[^&]+/, "token=x"));
    ws.on("framereceived", (f) => frames.push(String(f.payload).slice(0, 160).replace(/\d{15,}/g, "<id>")));
});
for (const url of ["https://sleeper.com/draft/nfl/" + (ids[0] ?? "1"), "https://sleeper.com/draftboards"]) {
    try {
        await page.goto(url, { waitUntil: "domcontentloaded", timeout: 45000 });
        await page.waitForTimeout(12000);
        out("PAGE", url, "->", page.url().replace(/\d{15,}/g, "<id>"));
        out("TEXT", (await page.evaluate(() => document.body.innerText)).slice(0, 400).replace(/\s+/g, " "));
    } catch (e) { out("PAGE", url, "ERR", String(e).slice(0, 200)); }
}
out("FRAMES", frames.length);
for (const f of frames.slice(0, 25)) out("  ", f);
await browser.close();

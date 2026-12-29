import { json } from "../league-answers.mjs";
import { openTab, switchTo, closeList } from "../league-page-tools.mjs";

export default function screens() {
    const list = [];
    // A link to a league that isn't there any more (#1549), and one that Sleeper can't read.
    for (const [name, status] of [
        ["league-gone", 404],
        ["league-site-down", 503],
    ])
        list.push({
            name,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/leagues/1180208371531350099/**", (route) =>
                    json(route, { detail: "Sleeper is unavailable" }, status),
                );
                await page.locator(".otl-tabs").waitFor();
                await page.evaluate(() => {
                    globalThis.location.hash = "#lineup/sleeper/1180208371531350099/someone";
                });
                const said = { 404: "This league isn't here any more", 503: "Sleeper isn't" };
                await page.getByText(said[status]).waitFor();
            },
        });
    // "Try again" by keyboard: the button goes away, and the person ends on the page's heading.
    list.push({
        name: "league-try-again",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            let down = true;
            await page.route("**/waivers**", (route) =>
                down ? json(route, { detail: "Sleeper is down" }, 500) : route.fallback(),
            );
            await openTab(page, "Waivers");
            // The page follows the tap a moment later (ui/after-paint.ts): not This week's button.
            await page.getByRole("heading", { level: 1, name: "Waivers" }).waitFor();
            const again = page.getByRole("button", { name: "Try again" });
            await again.waitFor();
            down = false;
            await again.press("Enter");
            await page.waitForFunction(
                () => document.activeElement?.id === "otl-moves-title",
                null,
                { timeout: 5000 },
            );
        },
    });
    // The hosting is off: its own 404 (and a 502 page) on every call. No page may blame the
    // league, the Sleeper name or ESPN; each says the server is switched off.
    for (const [tab, platform, host] of [
        ["Lineup", "Sleeper", "404"],
        ["Power rankings", "Sleeper", "404"],
        ["Playoff odds", "Sleeper", "502"],
        ["Lineup", "ESPN", "404"],
    ])
        list.push({
            name: `league-server-off-${tab.toLowerCase().replace(" ", "-")}-${platform.toLowerCase()}-${host}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/api/v1/**", (route) =>
                    host === "404"
                        ? route.fulfill({
                              status: 404,
                              contentType: "application/json",
                              headers: { "x-railway-fallback": "true" },
                              body: JSON.stringify({
                                  status: "error",
                                  code: 404,
                                  message: "Application not found",
                              }),
                          })
                        : route.fulfill({
                              status: 502,
                              contentType: "text/html",
                              body: "<html><body>Bad Gateway</body></html>",
                          }),
                );
                if (platform === "ESPN") {
                    await switchTo(page, "ESPN");
                    await closeList(page);
                }
                await openTab(page, tab);
                await page.getByText("switched off or restarting").first().waitFor();
            },
            verify: async (page) => {
                const text = await page.locator("body").innerText();
                return [
                    "wasn't found",
                    "Open the league on ESPN",
                    "No ESPN read",
                    "No Sleeper user",
                    "No season history from ESPN",
                ]
                    .filter((wrong) => text.includes(wrong))
                    .map((wrong) => `the page says "${wrong}" when the server is off`);
            },
        });
    return list;
}

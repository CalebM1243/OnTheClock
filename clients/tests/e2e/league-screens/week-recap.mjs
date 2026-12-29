import { openTab, tabScreens } from "../league-page-tools.mjs";

/** The League page counts the person's leagues a few seconds after it opens (useSeveral), so
 * on a slow run these reads land during whatever is being checked. Path and query. */
const LEAGUE_COUNT =
    /^\/api\/v1\/(sleeper\/users\/[^/]+\/leagues\?last=true|espn\/leagues|practice\/espn-leagues)$/;

export default function screens() {
    const list = [...tabScreens("week-recap", "Week recap", "Awards")];
    // Week recap with every game's two lineups and benches open (#2044): nothing is read
    // for them, and they fit a phone.
    for (const extremes of [false, true])
        list.push({
            name: `league-week-recap-lineups${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            verify: null,
            act: async (page) => {
                await openTab(page, "Week recap");
                await page.getByRole("heading", { name: "Awards" }).waitFor();
                const asked = [];
                // Not the recap's own late read of score corrections, or the page's count of
                // leagues: both may land here.
                page.on("request", (r) => {
                    const url = new URL(r.url());
                    const { pathname } = url;
                    if (!pathname.startsWith("/api/v1/")) return;
                    if (pathname.startsWith("/api/v1/corrections/")) return;
                    if (!LEAGUE_COUNT.test(pathname + url.search)) asked.push(r.url());
                });
                const shut = page.locator('.otw-open[aria-expanded="false"]');
                while ((await shut.count()) > 0) await shut.first().click();
                const games = await page.locator(".otw-open").count();
                await page
                    .locator(".otw-past")
                    .nth(games - 1)
                    .waitFor();
                for (const bench of await page.locator(".otw-past summary").all())
                    await bench.click();
                if (asked.length > 0) throw new Error(`opening lineups asked for ${asked[0]}`);
            },
        });
    return list;
}

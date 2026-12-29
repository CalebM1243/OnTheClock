import { openTab, tabScreens } from "../league-page-tools.mjs";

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
                // Not the recap's own late read of score corrections, which may land here.
                page.on("request", (r) => {
                    const url = r.url();
                    if (url.includes("/api/v1/") && !url.includes("/api/v1/corrections/"))
                        asked.push(url);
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

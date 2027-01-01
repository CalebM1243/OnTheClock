import { json } from "../league-answers.mjs";
import { switchLeague, leagueBarShowsWhole } from "../league-page-tools.mjs";

export default function screens() {
    const list = [];
    // Every league of both sites in one list (#1472).
    for (const extremes of [false, true])
        list.push({
            name: `league-switch-list${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/espn/leagues", (route) =>
                    json(
                        route,
                        ["1754690", "1754691"].map((leagueId, i) => ({
                            leagueId,
                            season: 2026,
                            teams: 10,
                            readAt: new Date(Date.now() - 9 * i * 24 * 3600 * 1000).toISOString(),
                            drafted: true,
                            seasonOver: false,
                        })),
                    ),
                );
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await switchLeague(page).click();
                await page.getByRole("list", { name: "Your leagues" }).waitFor();
                await page.getByRole("button", { name: "Add a league" }).waitFor();
                await leagueBarShowsWhole(page);
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-switch${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await switchLeague(page).click();
                await leagueBarShowsWhole(page);
                await page.getByRole("button", { name: "Add a league" }).click();
                await page.getByLabel("Your Sleeper username").fill("someone");
                await page.getByRole("button", { name: "Find my leagues" }).click();
                await page.getByRole("list", { name: "Your Sleeper leagues" }).waitFor();
                await leagueBarShowsWhole(page);
            },
        });
    return list;
}

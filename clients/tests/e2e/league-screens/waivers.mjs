import { LEAGUE } from "../league-answers.mjs";
import { switchLeague, leagueBarShowsWhole, tabScreens } from "../league-page-tools.mjs";

export default function screens() {
    return [
        ...tabScreens("waivers", "Waivers", null, {
            then: async (page) => {
                // A remembered league is one bar; the chooser opens on request.
                await leagueBarShowsWhole(page);
                await switchLeague(page).click();
                await leagueBarShowsWhole(page);
                await page.getByRole("button", { name: "Add a league" }).click();
                await page.getByText("Use a league link instead").click();
                await page.getByLabel("Sleeper league link or number").fill(LEAGUE);
                await page.getByLabel("Your Sleeper username").fill("someone");
                await page.getByRole("button", { name: "Use this league" }).click();
                await page.getByRole("heading", { name: /waiver moves/ }).waitFor();
            },
        }),
    ];
}

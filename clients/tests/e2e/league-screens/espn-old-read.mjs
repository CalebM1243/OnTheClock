import { fileURLToPath } from "node:url";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { json } from "../league-answers.mjs";
import { switchTo } from "../league-page-tools.mjs";

const root = fileURLToPath(new URL("../../..", import.meta.url));

export default function screens() {
    const list = [];
    // An ESPN league read 9 days ago, before its draft (issue #997): the bar and the
    // chooser both say how old the read is, and the advice tab explains instead of
    // showing a stale lineup.
    list.push({
        name: "league-espn-read-9-days-old",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            const readAt = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
            await page.route("**/api/v1/espn/leagues**", (route) => {
                const path = new URL(route.request().url()).pathname;
                if (path.endsWith("/api/v1/espn/leagues"))
                    return json(route, [{ leagueId: "111", season: 2027, readAt }]);
                return json(route, { detail: "last read before its draft" }, 409);
            });
            await switchTo(page, "ESPN");
            await page
                .getByText(/Last read on ESPN 9 days ago/)
                .first()
                .waitFor();
            // The chooser stays open over the page, but its list can come after the line.
            const chooser = page.getByRole("list", { name: "Your ESPN leagues" });
            await chooser.waitFor();
        },
        verify: async (page) => {
            const lines = await page.getByText(/Last read on ESPN 9 days ago/).count();
            return lines === 2
                ? []
                : [`expected the age in the bar and the chooser, found ${lines}`];
        },
    });
    // The same league on day 9 on the Scouting page (its report, with its age) and the
    // Practice page (still listed: its copy lives two weeks).
    list.push({
        name: "scouting-espn-read-9-days-old",
        path: "/scouting/",
        extremes: false,
        act: async (page) => {
            const readAt = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
            const report = JSON.parse(
                readFileSync(join(root, "tests/fixtures/scouting-report.json"), "utf8"),
            );
            await page.route("**/api/v1/espn/leagues**", (route) =>
                json(
                    route,
                    new URL(route.request().url()).pathname.endsWith("/api/v1/espn/leagues")
                        ? [{ leagueId: "111", season: 2027, readAt }]
                        : { ...report, platform: "espn", readAt },
                ),
            );
            // The League page's choice is what Scouting's bar reads (an ESPN league: its id).
            await page.evaluate(() => {
                globalThis.localStorage.setItem("ontheclock.league.platform.v1", "espn");
                globalThis.localStorage.setItem("ontheclock.league.espn.v1", "111");
                // The first visit may have saved "Your league" as the Sleeper one by now. The
                // League page moves that record along with its choice; here it goes.
                globalThis.localStorage.removeItem("ontheclock.setup.v1");
            });
            await page.reload();
            await page
                .getByText(/9 days old/)
                .first()
                .waitFor();
        },
    });
    list.push({
        name: "practice-espn-league-day-9",
        path: "/practice/",
        extremes: false,
        act: async (page) => {
            await page.route("**/api/v1/practice/espn-leagues", (route) =>
                json(route, [
                    {
                        leagueId: "111",
                        name: "Office League",
                        teams: 12,
                        draftType: "snake",
                        yourTeam: null,
                    },
                ]),
            );
            // Without the practice draft `remember` saved, the page opens on its setup.
            await page.evaluate(() => {
                globalThis.localStorage.removeItem("ontheclock.practice.v1");
                // "Your league" follows the League page's choice: this ESPN league.
                globalThis.localStorage.setItem("ontheclock.league.platform.v1", "espn");
                globalThis.localStorage.setItem("ontheclock.league.espn.v1", "111");
            });
            await page.reload();
            await page
                .getByText(/Office League/)
                .first()
                .waitFor({ state: "attached" });
        },
    });
    return list;
}

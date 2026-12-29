import { playoffOddsOver } from "../league-fixture.mjs";
import { json, userLeagues } from "../league-answers.mjs";

/** Off-season rows on a laptop have room for their words. */
async function offSeasonRows(page) {
    const narrow = await page
        .locator(".otl-off .otl-menu-text")
        .evaluateAll((els) => els.filter((el) => el.getBoundingClientRect().width < 150).length);
    return narrow === 0 ? [] : [`${narrow} off-season rows squeeze their words`];
}

/** A finished league: its first tab, its recap, and its card among all your leagues. */
function finishedScreens(extremes) {
    const more = extremes ? "-extremes" : "";
    const shared = {
        path: "/league/",
        extremes,
        state: {
            guillotine: false,
            name: "Office",
            status: "complete",
            draftId: "9001",
            hasPlayers: true,
        },
    };
    const over = (page) =>
        page.route("**/playoff-odds**", (route) => json(route, playoffOddsOver(extremes)));
    const first = async (page) => {
        await over(page);
        await page.reload();
        await page.getByText("Out in the semifinals").waitFor();
        await page.getByRole("button", { name: "Off-season", exact: true }).waitFor();
    };
    return [
        { ...shared, name: `league-off-season${more}`, act: first, verify: offSeasonRows },
        {
            ...shared,
            name: `league-recap-over${more}`,
            act: async (page) => {
                await first(page);
                await page.getByRole("button", { name: "See the season recap" }).click();
                await page.getByRole("heading", { name: /^Your (season|awards)$/ }).waitFor();
            },
        },
        {
            ...shared,
            name: `leagues-over${more}`,
            act: async (page) => {
                await over(page);
                const ended = userLeagues(extremes).map((one) => ({ ...one, status: "complete" }));
                await page.route("**/sleeper/users/**", (route) => json(route, ended));
                await page.evaluate(() =>
                    globalThis.localStorage.setItem(
                        "ontheclock.league.count.v1",
                        JSON.stringify({ n: 2, at: Date.now() }),
                    ),
                );
                await page.reload();
                await page.getByText("Out in the semifinals").nth(1).waitFor();
            },
        },
    ];
}

export default function screens() {
    const list = [];
    list.push(...finishedScreens(false), ...finishedScreens(true));
    return list;
}

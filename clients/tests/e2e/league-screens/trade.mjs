import { join } from "node:path";

import {
    tradeAnalysis,
    tradeIdeas,
    tradeIdeasNamed,
    tradeIdeasWithOffers,
    tradeLeague,
} from "../league-fixture.mjs";
import { json } from "../league-answers.mjs";
import { openTab, switchTo, closeList, tabScreens } from "../league-page-tools.mjs";
const SHOTS = process.env.OTC_SHOTS ?? null;

/** Both sides' rosters: what the phone leaves closed is opened from its card. */
async function openRosters(page) {
    await page.getByRole("button", { name: "Find a trade", exact: true }).waitFor();
    const add = page.getByRole("button", { name: /^Add a player/ });
    while ((await add.count()) > 0) await add.first().click();
}

/** On a phone the trade analyzer has no box that scrolls inside the page, and "Analyze
 * trade" is in view with what is picked once each side has a player (#946). */
async function phoneTradeFits(page) {
    const boxes = await page
        .locator(".otl-trade-players")
        .evaluateAll((lists) => lists.map((el) => [el.clientHeight, el.scrollHeight]));
    for (const [client, scroll] of boxes)
        if (client < scroll)
            throw new Error(`a player list scrolls inside: ${client} of ${scroll}`);
    const bar = await page.locator(".otl-analyze-bar").boundingBox();
    const height = page.viewportSize()?.height ?? 0;
    if (bar === null || bar.y + bar.height > height + 1 || bar.y < 0)
        throw new Error("the Analyze trade bar is not in view");
    // In view is not enough: the app bar at the foot of the screen is drawn over the page.
    const covered = await page.getByRole("button", { name: "Analyze trade" }).evaluate((button) => {
        const box = button.getBoundingClientRect();
        const over = document.elementFromPoint(box.x + box.width / 2, box.bottom - 4);
        return button.contains(over) ? null : (over?.closest("nav")?.className ?? "something");
    });
    if (covered !== null) throw new Error(`Analyze trade is under ${covered}`);
    await page.getByText(/^You give .*, get /).waitFor();
}

/** A name typed for "You get" finds its man on other teams too, and one tap takes him and
 * his team (#1608). Leaves nobody chosen. */
async function searchTheLeague(page) {
    const get = page.locator(".otl-trade-team").nth(1);
    const team = get.getByRole("combobox");
    const before = await team.inputValue();
    await get.getByRole("searchbox").fill("an");
    await get.getByRole("heading", { name: "On other teams" }).waitFor();
    if (SHOTS !== null) {
        await get.screenshot({
            path: join(SHOTS, `trade-search-${page.viewportSize()?.width}.png`),
        });
    }
    await get.locator(".otl-others + ul input").first().click();
    if ((await team.inputValue()) === before) throw new Error("the team did not follow");
    await get.locator(".otl-trade-players input:checked").uncheck();
}

export default function screens() {
    const list = [
        ...tabScreens("trade", "Trades", "What this trade changes", {
            then: async (page) => {
                // One tap from the top to the analyzer, then one player from each
                // side, then the analysis.
                // The check is what opens, with your roster (both on a laptop).
                await openRosters(page);
                const phone = (page.viewportSize()?.width ?? 1000) <= 640;
                await searchTheLeague(page);
                for (const team of await page.locator(".otl-trade-team").all()) {
                    await team.locator(".otl-trade-players input[type=checkbox]").first().check();
                    // The last player of a long list can be reached under the bar.
                    await team.locator(".otl-trade-players input[type=checkbox]").last().check();
                    await team.locator(".otl-trade-players input[type=checkbox]").last().uncheck();
                }
                if (phone) await phoneTradeFits(page);
                await page.getByRole("button", { name: "Analyze trade" }).click();
                await page.getByRole("heading", { name: "What this trade changes" }).waitFor();
                await page
                    .getByText(/^(Better|Worse|About even) for you$/)
                    .first()
                    .waitFor();
                // A suggested trade fills both sides of the analyzer.
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                // One tap on an idea answers it.
                await page
                    .getByRole("button", { name: /^Check this trade/ })
                    .first()
                    .click();
                await page.getByRole("heading", { name: "What this trade changes" }).waitFor();
            },
        }),
    ];
    for (const extremes of [false, true])
        list.push({
            name: `league-trade-offers${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) =>
                    json(route, tradeIdeasWithOffers(extremes)),
                );
                await openTab(page, "Trades");
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                await page.getByRole("heading", { name: "Your offers" }).waitFor();
                await page.getByRole("button", { name: "They accepted" }).waitFor();
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-trade-named${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) =>
                    route.request().postData()?.includes('"get"')
                        ? json(route, tradeIdeasNamed(extremes))
                        : json(route, tradeIdeas(extremes)),
                );
                await openTab(page, "Trades");
                // (The button stands under a chosen player, so he is chosen first.)
                await openRosters(page);
                const theirs = page
                    .locator(".otl-trade-team")
                    .nth(1)
                    .locator("input[type=checkbox]");
                // Six players are never all kickers and defenses, who have no button.
                for (let k = 0; k < 6; k += 1) await theirs.nth(k).check();
                await page
                    .locator(".otl-trade-team")
                    .nth(1)
                    .getByRole("button", { name: "Done", exact: true })
                    .click();
                await page
                    .getByRole("button", { name: /^Find offers for him/ })
                    .first()
                    .click();
                await page.getByRole("heading", { name: /^Offers for / }).waitFor();
                await page.getByRole("button", { name: "Back to the usual ideas" }).waitFor();
            },
        });
    list.push({
        name: "league-trade-offers-ideas-hidden",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            // A league that keeps players gets no ideas, and the person's offers are read alone.
            await page.route("**/trade-league**", (route) =>
                json(route, { ...tradeLeague(), keepsPlayers: true }),
            );
            await page.route("**/trade-offers**", (route) =>
                json(route, tradeIdeasWithOffers().offers),
            );
            await openTab(page, "Trades");
            await page.getByRole("heading", { name: "Your offers" }).waitFor();
            await page.getByRole("button", { name: "They accepted" }).waitFor();
        },
    });
    for (const [state, status, body, text] of [
        ["empty", 200, { ...tradeIdeas(), ideas: [] }, "No trade looks worth offering this week."],
        ["too-slow", 503, { detail: "slow" }, "couldn't look for trades"],
    ])
        list.push({
            name: `league-trade-ideas-${state}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) => json(route, body, status));
                await openTab(page, "Trades");
                // The ideas are behind the switch, and are asked for once it is opened.
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                await page.getByText(text).waitFor();
            },
        });
    for (const [state, ideas, text] of [
        ["", tradeIdeas(), "On ESPN leagues this was only tested on made-up leagues."],
        ["-empty", { ...tradeIdeas(), ideas: [] }, "No trade looks worth offering this week."],
        [
            "-no-scoring",
            {
                ...tradeIdeas(),
                ideas: [],
                unavailable: "Open your league on ESPN with the newest extension first.",
            },
            "Open your league on ESPN with the newest extension first.",
        ],
    ])
        list.push({
            name: `league-trade-ideas-espn${state}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/api/v1/espn/leagues**", (route) => {
                    const path = new URL(route.request().url()).pathname;
                    if (path.endsWith("/trade-league")) return json(route, tradeLeague());
                    if (path.endsWith("/trade-ideas")) return json(route, ideas);
                    if (path.endsWith("/trade-analysis")) return json(route, tradeAnalysis(false));
                    return json(route, [
                        { leagueId: "111", season: 2026, readAt: "2026-12-15T00:00:00Z" },
                    ]);
                });
                await switchTo(page, "ESPN");
                await closeList(page);
                await openTab(page, "Trades");
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                // How far to trust the ideas is folded under them.
                if (state === "") await page.getByText("How good are these ideas?").click();
                await page.getByText(text).first().waitFor();
            },
        });
    return list;
}

import { openTab } from "../league-page-tools.mjs";

export default function screens() {
    const list = [];
    // A guillotine league's own pages: the week, the race on one page, and how it ended.
    for (const extremes of [false, true])
        for (const [name, tab, text, guillotine] of [
            ["week-guillotine", "This week", /to survive this week/, true],
            ["whos-left", "Who's left", "4 teams still in", true],
            ["trades-guillotine", "Trades", /suggest trades in guillotine/, true],
            ["week-knocked-out", "This week", "Knocked out in week 8", "out"],
            ["lineup-knocked-out", "Lineup", /week 8/, "out"],
            ["waivers-knocked-out", "Waivers", "The teams still in", "out"],
        ])
            list.push({
                name: `league-${name}${extremes ? "-extremes" : ""}`,
                path: "/league/",
                extremes,
                guillotine,
                act: async (page) => {
                    await openTab(page, tab);
                    await page.getByText(text).first().waitFor();
                },
            });
    return list;
}

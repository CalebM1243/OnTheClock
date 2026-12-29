import { lineupAdvice } from "../league-fixture.mjs";
import { json } from "../league-answers.mjs";
import { tabScreens } from "../league-page-tools.mjs";

/** The Lineup answer once your final is over, against 112.8. */
const wonFinal = (points) => ({
    ...lineupAdvice(),
    ...{ week: 17, oddsIfTheyFix: null, holes: [], changes: [], upside: null, closeCalls: [] },
    playoffs: { round: "final", state: "in", lastWeek: true },
    live: {
        ...{ points, opponentPoints: 112.8, left: 0, opponentLeft: 0 },
        ...{ rough: false, unscored: false, ended: false, known: true, asOf: null },
    },
});

/** On a laptop with nothing to change, the line that says so runs across and the best lineup
 * starts at the left edge under it: no column left empty. */
async function calmLineup(page, settings) {
    if (settings.viewport.width < 900) return [];
    const [line, best] = await Promise.all(
        [".otl-fine", ".otl-lineup-right"].map((at) => page.locator(at).boundingBox()),
    );
    return Math.abs(line.x - best.x) < 2 && best.y > line.y && line.width > best.width
        ? []
        : ["the best lineup doesn't start under the line that says the lineup is fine"];
}

export default function screens() {
    const list = [...tabScreens("lineup", "Lineup", "Best lineup")];
    for (const extremes of [false, true])
        list.push({
            name: `league-lineup-fine${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            fine: true,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByText("Your lineup is fine").waitFor();
            },
            verify: extremes ? undefined : calmLineup,
        });
    // The final is over: the title fills the score card, second place does not.
    for (const [name, points, words] of [
        ["title", 128.4, "You won the title."],
        ["second", 104.8, "You finished second."],
    ])
        for (const tab of ["This week", "Lineup"])
            list.push({
                name: `league-${name}-${tab === "Lineup" ? "lineup" : "week"}`,
                path: "/league/",
                act: async (page) => {
                    await page.route("**/lineup?*", (route) => json(route, wonFinal(points)));
                    await page.reload();
                    await page.getByRole("button", { name: tab, exact: true }).click();
                    await page.getByText(words).waitFor();
                },
            });
    for (const extremes of [false, true])
        list.push({
            name: `league-both-lineups${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByRole("button", { name: "See both lineups" }).click();
                await page.getByRole("table", { name: "Starters" }).waitFor();
                await page.getByText("Both benches").click();
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-lineup-guillotine${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            guillotine: true,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByRole("heading", { name: "Who could go out" }).waitFor();
            },
        });
    return list;
}

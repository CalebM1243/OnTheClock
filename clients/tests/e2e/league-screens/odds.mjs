import { playoffOddsInPlayoffs } from "../league-fixture.mjs";
import { json } from "../league-answers.mjs";
import { openTab, tabScreens } from "../league-page-tools.mjs";

/** One line of the page's large figure, which is larger on a computer. */
const oneLine = (device) => (device.viewport.width >= 1200 ? 100 : 60);

/** The Playoff odds page on a phone: the chance is on screen at once and the
 * table opens on the newest week, not the oldest. */
async function oddsProblems(page, device, extremes) {
    const out = [];
    const width = device.viewport.width;
    const now = page.locator(".otl-now");
    if ((await now.count()) !== 1) return ["odds: your own chance is not stated at the top"];
    const box = await now.boundingBox();
    // The extreme league name (about 100 W's) fills many lines above the card: only an
    // ordinary league must show the chance on the first screen.
    if (!extremes && width <= 420 && (box === null || box.y + box.height > 664))
        out.push(
            "odds: the chance and its sentence are not on screen without scrolling at 390 x 664",
        );
    const atEnd = (locator) =>
        locator.evaluate((el) => el.scrollWidth - el.clientWidth - el.scrollLeft <= 1);
    await page.getByText("Show as a table").click();
    await page.waitForTimeout(100);
    if (!(await atEnd(page.locator(".otl-scroll"))))
        out.push("odds: the table does not open on the newest week");
    const shown = (await now.locator(".otl-now-num").textContent())
        ?.trim()
        .replace("over 99%", ">99%")
        .replace("under 1%", "<1%");
    const numBox = await now.locator(".otl-now-num").boundingBox();
    if (numBox && numBox.height > oneLine(device))
        out.push("odds: the big number breaks across lines");
    const last = await page
        .locator(".otl-odds-table tbody tr")
        .evaluateAll((rows) => rows.map((r) => [r.textContent, r.lastElementChild?.textContent]));
    if (!last.some(([, cell]) => cell?.trim() === shown))
        out.push(`odds: the number ${shown} is not the last value in the table`);
    return out;
}

/** The Playoff odds page once the playoffs have started: the chance at the title and its
 * sentence are on a phone's first screen, with the teams still in under them. */
async function playoffsProblems(page, device, extremes) {
    const out = [];
    const now = page.locator(".otl-now");
    if ((await now.count()) !== 1)
        return ["odds playoffs: your own chance is not stated at the top"];
    const box = await now.boundingBox();
    // An extreme league name fills many lines above the card: only an ordinary one must
    // show the chance on the first screen.
    if (!extremes && device.viewport.width <= 420 && (box === null || box.y + box.height > 664))
        out.push("odds playoffs: the chance is not on screen without scrolling at 390 x 664");
    const numBox = await now.locator(".otl-now-num").boundingBox();
    if (numBox === null || numBox.height > oneLine(device))
        out.push("odds playoffs: the big number breaks across lines");
    if (!(await now.textContent())?.includes("to win the title, from the semifinals"))
        out.push("odds playoffs: the big number does not say it is the title chance");
    const shown = await page.locator(".otl-br-round:not(.ot-sr)").count();
    if (shown !== (device.viewport.width < 900 ? 1 : 3))
        out.push(`odds playoffs: ${shown} bracket rounds are drawn`);
    if (
        !(await page
            .locator(".otl-br-round:not(.ot-sr) .otl-br-game[data-mine] .otl-br-you")
            .count())
    )
        out.push("odds playoffs: your game is not marked on the bracket");
    if ((await page.locator(".otl-bk-row").count()) !== 4)
        out.push("odds playoffs: the teams still in are not listed");
    if (!(await page.locator(".otl-bk-out").textContent())?.includes("out in the quarterfinals"))
        out.push("odds playoffs: the teams out are not listed");
    return out;
}

export default function screens() {
    const list = [
        ...tabScreens("odds", "Playoff odds", null, {
            verify: oddsProblems,
        }),
    ];
    for (const extremes of [false, true])
        list.push({
            name: `league-odds-playoffs${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            verify: (page, device) => playoffsProblems(page, device, extremes),
            act: async (page) => {
                await page.route("**/playoff-odds**", (route) =>
                    json(route, playoffOddsInPlayoffs(extremes)),
                );
                await openTab(page, "Playoff odds");
                await page.locator(".otl-bk").waitFor();
            },
        });
    return list;
}

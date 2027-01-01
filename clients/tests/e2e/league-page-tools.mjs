// What the League pages' browser checks share (league-pages and league-behaviour).
import { check } from "./audit.mjs";

/** Opens a League page by its name: straight from the buttons, or through "More". */
export async function openTab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("button", { name: label, exact: true }).click();
}

/** What opens the list of leagues: "Switch league", or on a phone the league's name in the
 * header. */
export const switchLeague = (page) =>
    page.locator('[aria-controls="otl-chooser"]').filter({ visible: true }).first();

/** The league bar shows whole (#937: another tab's `.otl-bar` rule cut it to 10 px, and a
 * click on the clipped button still worked, so only the sizes can tell). */
export async function leagueBarShowsWhole(page) {
    const bar = page.locator("section.otl-bar");
    await bar.waitFor({ state: "attached" });
    const { client, scroll } = await bar.evaluate((el) => ({
        client: el.clientHeight,
        // The way back to All leagues is taller than its line on purpose: it hangs out of it.
        scroll:
            el.scrollHeight +
            Math.min(
                0,
                ...[...el.querySelectorAll(":scope > .otl-back")].map((back) =>
                    Number.parseFloat(globalThis.getComputedStyle(back).marginBottom),
                ),
            ),
    }));
    // Its text may round to a pixel more than its box. On an upright phone the title is only
    // heard (issue #1689): the bar takes no room, or is a line of its own.
    const empty = client === 0 && (page.viewportSize()?.width ?? 0) <= 640;
    if (!empty && (client < scroll - 1 || client < 18))
        throw new Error(`the league bar is cut: ${client} px shown of ${scroll}`);
    const button = await switchLeague(page).boundingBox();
    if (button === null || button.height < 40) throw new Error("Switch league is cut");
}

/** A platform picked in the chooser the league bar opens. */
export async function switchTo(page, platform) {
    await leagueBarShowsWhole(page);
    await switchLeague(page).click();
    await leagueBarShowsWhole(page);
    // The sites are behind "Add a league", under the list of the person's leagues.
    await page.getByRole("button", { name: "Add a league" }).click();
    await page.getByRole("button", { name: platform, exact: true }).click();
}

/** The list of leagues stays open over the page until a league is picked or it is closed. */
export async function closeList(page) {
    await page.keyboard.press("Escape");
    await page.locator(".otl-sheet").waitFor({ state: "detached" });
}

/** The pages the four buttons open: they leave keyboard focus on the button. */
const BUTTON_TABS = new Set(["week", "lineup", "waivers", "trade"]);

/** Every page names its own heading (`data-page-heading`, issue #1204), and a page opened
 * from the More list has taken keyboard focus there: not on the body, not on a card below. */
export async function landsOnHeading(page, id) {
    await page.locator("[data-page-heading]").first().waitFor({ state: "attached" });
    if (BUTTON_TABS.has(id)) return;
    await page
        .waitForFunction(() => document.activeElement?.matches("[data-page-heading]"), null, {
            timeout: 5000,
        })
        .catch(() => {
            throw new Error(`${id}: keyboard focus is not on the page's heading`);
        });
}

/** The screens: a page, what to do on it, and what shows it has its data. */
/** Managers, Power rankings and Trades and pickups keep part of a row, or their charts, behind
 * a tap: opened, it has to fit as well. */
export async function openRow(page, id) {
    if (id === "weeks-ahead") {
        await page.locator(".otl-wk-press").first().click();
        await page.locator(".otl-wk-seats li").first().waitFor();
    }
    if (id === "power") {
        const said = page.locator(".otl-power-blurb");
        const before = await said.count();
        await page.locator(".otl-power-open").last().click();
        check((await said.count()) === before + 1, "a tap on a team opens its sentence");
    }
    const phone = (page.viewportSize()?.width ?? 1000) < 700;
    if (id === "managers" && phone) {
        await page
            .getByRole("button", { name: /^More about / })
            .first()
            .click();
        await page.locator(".otl-mgr-fold").waitFor();
    }
    if (id === "moves" && phone) {
        await page.getByText("Charts: every team, week by week").click();
        await page.getByRole("heading", { name: "Net points from moves, by team" }).waitFor();
    }
}

/** A page of the League's buttons or More list, opened by its name, with an ordinary season
 * and again with the values charts find hardest. `first` runs before anything else on it;
 * `then` replaces the usual wait for its heading `shown`. */
export function tabScreens(id, label, shown, { first, then, verify } = {}) {
    return [false, true].map((extremes) => ({
        name: `league-${id}${extremes ? "-extremes" : ""}`,
        path: "/league/",
        extremes,
        verify: verify ? (page, device) => verify(page, device, extremes) : null,
        act: async (page) => {
            await openTab(page, label);
            await landsOnHeading(page, id);
            if (first) await first(page);
            if (then) return then(page);
            await page.locator(".ots-frame h2").first().waitFor();
            if (shown !== null) await page.getByRole("heading", { name: shown }).waitFor();
            await openRow(page, id);
        },
    }));
}

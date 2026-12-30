import { LEAGUE } from "../league-answers.mjs";

export default function screens() {
    const list = [];
    for (const extremes of [false, true])
        list.push({
            name: `keepers${extremes ? "-extremes" : ""}`,
            path: "/keepers/",
            extremes,
            act: async (page) => {
                await page
                    .getByText(/^(Use another league or username|Read my keepers from Sleeper)$/)
                    .click();
                await page.getByLabel("League link or id").fill(LEAGUE);
                await page.getByLabel("Your Sleeper username").fill("someone");
                await page.getByRole("button", { name: "Read my league" }).click();
                // A fill is worked out at once.
                await page.locator(".otk-verdict").waitFor();
                await page.locator(".ots-frame h2").nth(1).waitFor();
                await page.waitForTimeout(150);
            },
        });
    return list;
}

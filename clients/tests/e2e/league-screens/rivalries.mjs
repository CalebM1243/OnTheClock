import { tabScreens } from "../league-page-tools.mjs";

export default function screens() {
    return [
        ...tabScreens("rivalries", "Rivalries", null, {
            first: async (page) => {
                // One rival opened: the screen then holds their games too.
                await page.locator(".otv-open").first().click();
                await page.getByRole("list", { name: "Every game" }).waitFor();
            },
        }),
    ];
}

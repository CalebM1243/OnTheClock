export default function screens() {
    const list = [];
    // Two teams side by side has no row under More: it is opened by its address.
    for (const extremes of [false, true])
        list.push({
            name: `league-two-teams${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.evaluate(() => (globalThis.location.hash = "#two-teams"));
                await page.getByRole("rowheader", { name: /Playoff chance/ }).waitFor();
            },
        });
    return list;
}

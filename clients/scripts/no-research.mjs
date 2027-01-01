/** Takes the research notes out of the demo's panel before its picture is taken: they are
 * only made up in the demo, and no research run is live. */
export async function hideResearch(page) {
    await page.locator("#overlay [data-testid=otc-panel]").evaluate((element) => {
        const sheet = globalThis.document.createElement("style");
        sheet.textContent = "details.otc-why { display: none !important; }";
        element.append(sheet);
    });
}

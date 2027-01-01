// What a screen reader would be told: every change of a live region (role="status",
// role="alert", aria-live) from the moment `heard` was last asked, and whether the region was
// on the page before it got the words. A region born already filled is often not read.
export async function listen(page) {
    await page.addInitScript(() => {
        globalThis.__heard = [];
        const last = new WeakMap();
        const REGIONS = "[role=status], [role=alert], [aria-live]:not([aria-live=off])";
        const scan = () => {
            for (const region of document.querySelectorAll(REGIONS)) {
                const words = (region.textContent ?? "").replace(/\s+/g, " ").trim();
                const before = last.get(region);
                if (before === words) continue;
                last.set(region, words);
                // What is hidden from the screen reader is not said.
                if (
                    words !== "" &&
                    region.closest("[hidden], [aria-hidden=true], [inert]") === null
                )
                    globalThis.__heard.push({
                        words,
                        born: before === undefined,
                        alert: region.getAttribute("role") === "alert",
                    });
            }
        };
        document.addEventListener("DOMContentLoaded", () => {
            scan();
            new globalThis.MutationObserver(scan).observe(document.documentElement, {
                subtree: true,
                childList: true,
                characterData: true,
            });
        });
    });
}

/** The messages since the last time this was asked. */
export const heard = (page) => page.evaluate(() => globalThis.__heard.splice(0));

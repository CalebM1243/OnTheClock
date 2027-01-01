// Pressing every control of a page with the keyboard (#1209): used by focus-sweep.e2e.mjs and
// more-screens.e2e.mjs.
import { drawn } from "./audit.mjs";

const CONTROLS = "button, summary, [role=button], [role=tab], input[type=checkbox]";
/** At most this many controls that look alike are pressed on one screen. */
const ALIKE = 2;

/** The controls on the page as it is, each with where it is in the list and what it is called. */
export const listed = (page) =>
    page.locator(CONTROLS).evaluateAll((all) =>
        all.flatMap((e, at) => {
            if (!e.checkVisibility() || e.disabled || e.getBoundingClientRect().width === 0)
                return [];
            const words = (
                e.getAttribute("aria-label") ??
                e.closest("label")?.textContent ??
                e.textContent
            )
                .replace(/\s+/g, " ")
                .trim()
                .slice(0, 50);
            const kind = `${e.tagName}.${e.className || e.closest("[class]")?.className}`;
            // The page's frame (header, bars, foot) is the same on every screen.
            const framed = e.closest(".ot-sitenav, .ot-bar, .ot-sitefoot, header") !== null;
            return [{ at, words, kind, framed }];
        }),
    );

/** Presses one control; true when focus is on something afterwards, or the page was left. */
export async function press(page, { at }, load) {
    const control = page.locator(CONTROLS).nth(at);
    await control.focus();
    const from = new URL(page.url()).pathname;
    const checkbox = await control.evaluate((e) => e.matches("input[type=checkbox]"));
    // The page counts as drawn from the press on, not from when it opened.
    await page.evaluate(() => delete globalThis.otcDrawn);
    await page.keyboard.press(checkbox ? "Space" : "Enter");
    // What the press asks for has come once the network is quiet. A busy runner may never report
    // that (see `drawn`): then the page has to have stopped changing.
    await page.waitForLoadState("networkidle", { timeout: 5_000 }).catch(() => drawn(page, load));
    // What the press started has drawn once two frames have passed and focus has had its turn.
    await page.evaluate(
        () =>
            new Promise((done) => {
                globalThis.requestAnimationFrame(() =>
                    globalThis.requestAnimationFrame(() => setTimeout(done, 50)),
                );
            }),
    );
    if (new URL(page.url()).pathname !== from) return true;
    // A step that waits for something (a sheet closing, a fold) gets a moment to move focus.
    return page
        .waitForFunction(
            () => {
                const at = document.activeElement;
                return at !== null && at !== document.body;
            },
            null,
            { timeout: 1_000 },
        )
        .then(
            () => true,
            () => false,
        );
}

/** The controls to press on a screen: two of each kind, and the frame's only once in all. */
export function pick(controls, framed) {
    const seen = new Map();
    return controls.filter((control) => {
        if (control.framed) {
            const key = `${control.kind} ${control.words}`;
            if (framed.has(key)) return false;
            framed.add(key);
            return true;
        }
        const count = (seen.get(control.kind) ?? 0) + 1;
        seen.set(control.kind, count);
        return count <= ALIKE;
    });
}

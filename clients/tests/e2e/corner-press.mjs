/** A real press beside the words of a button that covers its card (#3215). `element.click()`
 * and a click on the button's own middle pass even when the card is dead, so this presses
 * the far corner of the card with a mouse or a finger. */

/** A point near the card's lower right that the button's cover takes, outside its own box. */
function corner(button) {
    const card = (button.offsetParent ?? document.body).getBoundingClientRect();
    const own = button.getBoundingClientRect();
    for (const dy of [6, 14, 24, 40])
        for (const dx of [6, 24, 60, 120]) {
            const x = card.right - dx;
            const y = card.bottom - dy;
            const beside = x > own.right || x < own.left || y > own.bottom || y < own.top;
            if (beside && document.elementFromPoint(x, y) === button) return { x, y };
        }
    return null;
}

/** Presses the first, middle and last covered buttons of the page, or `every` one. Returns how many were pressed and what
 * the presses that reached no button were on. */
export async function pressCorners(page, { touch = false, selector = ".ot-cover", every } = {}) {
    const all = page.locator(`${selector}:visible`);
    const count = await all.count();
    const missed = [];
    let pressed = 0;
    const some = new Set([0, Math.floor(count / 2), count - 1]);
    for (const i of count === 0 ? [] : every ? Array(count).keys() : some) {
        const button = all.nth(i);
        await button.evaluate((b) =>
            (b.offsetParent ?? b).scrollIntoView({ block: "center", behavior: "instant" }),
        );
        const at = await button.evaluate(corner);
        if (at === null) continue;
        await button.evaluate((b) => {
            delete b.dataset.pressed;
            const once = (event) => {
                // Counted only: the page stays as it is for the next one.
                event.preventDefault();
                event.stopImmediatePropagation();
                b.dataset.pressed = "yes";
            };
            b.addEventListener("click", once, { capture: true, once: true });
        });
        if (touch) await page.touchscreen.tap(at.x, at.y);
        else {
            await page.mouse.move(at.x, at.y);
            await page.mouse.down();
            await page.waitForTimeout(120);
            await page.mouse.up();
        }
        await page.waitForTimeout(100);
        pressed += 1;
        if ((await button.getAttribute("data-pressed")) !== "yes")
            missed.push((await button.textContent()).trim().slice(0, 60));
    }
    return { pressed, missed };
}

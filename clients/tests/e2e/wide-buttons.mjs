// On a laptop, buttons and switches are the size of their words (#2748).

/** Buttons wider than 420 px, or than twice their words (short words keep a usual minimum).
 * The one main action of a card in a narrow column may fill it. */
export async function wideButtons(page) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForTimeout(100);
    return page.evaluate(() =>
        [...document.querySelectorAll(".ot-btn, .ot-seg button, .otl-lately-tabs button")].flatMap(
            (button) => {
                const width = button.getBoundingClientRect().width;
                const card = button.closest(".ots-card")?.getBoundingClientRect().width;
                if (width === 0 || (button.dataset.kind === "primary" && card <= 480)) return [];
                const range = document.createRange();
                range.selectNodeContents(button);
                const words = range.getBoundingClientRect().width;
                if (width <= 420 && width <= Math.max(2 * words, 112)) return [];
                return [
                    `a stretched button at 1440: "${button.textContent.trim()}" is ${Math.round(width)} px for ${Math.round(words)} px of words`,
                ];
            },
        ),
    );
}

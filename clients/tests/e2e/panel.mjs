// Looking at the on-page panel from a test (shared by the e2e scripts).

export const WAIT = 20_000;

/** The panel lives in a closed shadow root, which page script (and so Playwright's
 * own locators) cannot enter. The browser's debugging protocol can, as its developer
 * tools can; these few helpers look at the panel and press its buttons through it. */
export function panelOf(page, cdp) {
    async function call(body, argument) {
        const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true });
        let shadow = null;
        const walk = (node) => {
            const attributes = node.attributes ?? [];
            const id = attributes[attributes.indexOf("id") + 1];
            if (attributes.includes("id") && id === "ontheclock-overlay") {
                shadow = node.shadowRoots?.[0] ?? null;
            }
            for (const child of node.children ?? []) walk(child);
        };
        walk(root);
        if (shadow === null) return { missing: true };
        const { object } = await cdp.send("DOM.resolveNode", {
            backendNodeId: shadow.backendNodeId,
        });
        const answer = await cdp.send("Runtime.callFunctionOn", {
            objectId: object.objectId,
            functionDeclaration: body.toString(),
            arguments: [{ value: argument ?? null }],
            returnByValue: true,
        });
        if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.text);
        return { kind: shadow.shadowRootType, value: answer.result.value };
    }
    async function until(what, attempt) {
        const end = Date.now() + WAIT;
        for (;;) {
            const found = await attempt().catch(() => undefined);
            if (found !== undefined && found !== null && found !== false) return found;
            if (Date.now() > end) throw new Error(`e2e: waited too long for ${what}`);
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
    }
    /** Where the middle of the first element matching `selector` (and holding
     * `text`, or being the `index`th) is on the screen. */
    function middle({ selector, text, index }) {
        let all = [...this.querySelectorAll(selector)];
        if (text !== null && text !== undefined) {
            all = all.filter(
                (e) => e.getAttribute("aria-label") === text || e.textContent.includes(text),
            );
        }
        const element = all[index ?? 0];
        if (!element) return null;
        element.scrollIntoView({ block: "center" });
        const box = element.getBoundingClientRect();
        if (box.width === 0 || box.height === 0) return null;
        return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    }
    return {
        kind: async () => (await call(() => null)).kind ?? null,
        /** Run `body` with the shadow root as `this` and `argument`; its JSON-able answer. */
        evaluate: async (body, argument) => (await call(body, argument)).value ?? null,
        text: async () =>
            (
                await call(function () {
                    return [...this.children]
                        .filter((e) => e.localName !== "style")
                        .map((e) => e.textContent)
                        .join(" ");
                })
            ).value ?? "",
        /** The text of the first element matching `selector`, or null if none. */
        query: async (selector) =>
            (
                await call(function (s) {
                    return this.querySelector(s)?.textContent ?? null;
                }, selector)
            ).value ?? null,
        /** What is typed into the first input matching `selector`, or null if none. */
        value: async (selector) =>
            (
                await call(function (s) {
                    return this.querySelector(s)?.value ?? null;
                }, selector)
            ).value ?? null,
        /** Wait until the first element matching `selector` has the cursor. */
        async hasFocus(selector) {
            await until(`${selector} to have the cursor`, async () => {
                const answer = await call(function (s) {
                    const found = this.querySelector(s);
                    return found !== null && this.activeElement === found;
                }, selector);
                return answer.value === true;
            });
        },
        async see(text) {
            await until(`the panel to show "${text}"`, async () =>
                (await this.text()).includes(text),
            );
        },
        async has(selector) {
            await until(`${selector} in the panel`, async () => {
                const answer = await call(function (s) {
                    return this.querySelector(s) !== null;
                }, selector);
                return answer.value === true;
            });
        },
        /** A real click, by the mouse, on an element of the panel. */
        async click(selector, pick = {}) {
            const at = await until(`${selector} to press`, async () => {
                return (await call(middle, { selector, ...pick })).value;
            });
            await page.mouse.click(at.x, at.y);
        },
    };
}

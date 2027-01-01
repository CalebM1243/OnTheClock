// What a person would call broken on a page, however odd its data is: words cut off, drawn
// over each other, sticking out of their card or squeezed to a letter a line, and values that
// were never meant to be read ("NaN", "undefined"). Used by untidy.e2e.mjs.

/** Text nobody should ever see, wherever it stands on a page. */
export const NEVER_SAID =
    /\bNaN\b|\bundefined\b|\bnull\b|\bInfinity\b|\[object |Invalid Date|(?<![\d.])-0(?:\.0+)?(?![\d.])|(?<![\d.,-])1 (?:weeks|teams|players|games|picks|points|leagues|trades|wins|losses)\b/u;

/** The page's text faults as lines (at most `limit` of each kind). Reads what is drawn, so
 * the page must have settled. `scope` is a selector, or null for the whole page. */
export async function textProblems(page, { limit = 4, scope = null } = {}) {
    // A card far below the window is not drawn until it comes near, and stands as tall as it is
    // guessed to be: its words then measure as lying over the next card's. All of it is drawn.
    await page.addStyleTag({ content: "* { content-visibility: visible !important; }" });
    return page.evaluate(
        ({ limit, scope, never }) => {
            const root = scope === null ? document.body : document.querySelector(scope);
            if (root === null) return [`text: nothing matches ${scope}`];
            const bad = new RegExp(never, "u");
            const style = (el) => globalThis.getComputedStyle(el);
            const found = { said: [], cut: [], spills: [], squeezed: [], overlaps: [] };
            const note = (kind, line) => {
                if (found[kind].length < limit && !found[kind].includes(line))
                    found[kind].push(line);
            };
            const short = (text) => `"${text.trim().replace(/\s+/g, " ").slice(0, 40)}"`;
            const place = (el) => {
                const named = el.closest("[class]");
                return named === null
                    ? el.localName
                    : `${el.localName} in .${
                          String(named.className.baseVal ?? named.className)
                              .trim()
                              .split(/\s+/)[0]
                      }`;
            };
            const SCROLLS = new Set(["auto", "scroll"]);
            const HIDES = new Set(["hidden", "clip"]);
            const cuts = (css) => HIDES.has(css.overflowX) || SCROLLS.has(css.overflowX);
            /** Text for screen readers only, or behind a closed fold: nothing to see. */
            const unseen = (el) => {
                if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true }))
                    return true;
                for (let box = el; box !== null && box !== root; box = box.parentElement) {
                    const { width, height } = box.getBoundingClientRect();
                    const css = style(box);
                    const hides = HIDES.has(css.overflowX) || css.clip.startsWith("rect(0px, 0px");
                    if (hides && (width <= 2 || height <= 2)) return true;
                }
                return false;
            };
            const walker = document.createTreeWalker(root, globalThis.NodeFilter.SHOW_TEXT);
            const drawn = [];
            for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
                const text = node.textContent ?? "";
                const el = node.parentElement;
                if (text.trim() === "" || el === null) continue;
                if (el.closest("script, style, noscript, title, option, textarea, svg")) continue;
                if (unseen(el)) continue;
                const said = bad.exec(text);
                if (said !== null) note("said", `text: ${short(text)} says "${said[0]}"`);
                const range = document.createRange();
                range.selectNodeContents(node);
                const rects = [...range.getClientRects()].filter((r) => r.width > 1);
                // A font's box is taller than its letters: a line set tight (line-height 0.9)
                // counts as tall as its line.
                const tight = Number.parseFloat(style(el).lineHeight);
                const line = (r) => {
                    const spare = tight < r.height ? (r.height - tight) / 2 : 0;
                    return new globalThis.DOMRect(
                        r.left,
                        r.top + spare,
                        r.width,
                        r.height - 2 * spare,
                    );
                };
                /** What is left of a line once the boxes that hide what sticks out have cut it. */
                const shown = (r) => {
                    let [l, t, e, m] = [r.left, r.top, r.right, r.bottom];
                    for (
                        let box = el;
                        box !== null && box !== document.body;
                        box = box.parentElement
                    )
                        if (cuts(style(box))) {
                            const edge = box.getBoundingClientRect();
                            [l, t] = [Math.max(l, edge.left), Math.max(t, edge.top)];
                            [e, m] = [Math.min(e, edge.right), Math.min(m, edge.bottom)];
                        }
                    return new globalThis.DOMRect(l, t, Math.max(0, e - l), Math.max(0, m - t));
                };
                if (rects.length === 0) continue;
                let right = Math.max(...rects.map((r) => r.right));
                let left = Math.min(...rects.map((r) => r.left));
                const bottom = Math.max(...rects.map((r) => r.bottom));
                let floats = false;
                let scrolled = false;
                let inCard = true;
                for (let box = el; box !== null && box !== document.body; box = box.parentElement) {
                    const css = style(box);
                    if (css.position === "fixed" || css.position === "sticky") floats = true;
                    const edge = box.getBoundingClientRect();
                    if (HIDES.has(css.overflowX) && !scrolled) {
                        const dots =
                            css.textOverflow === "ellipsis" || css.webkitLineClamp !== "none";
                        // The rest is one tap away: a closed box with the button that opens it.
                        const opens =
                            box.parentElement.matches('[data-open="false"]') &&
                            box.parentElement.querySelector(":scope > button") !== null;
                        // A line put away whole, in a second column, is not one cut in two.
                        const away = opens && left >= edge.right - 1;
                        if (!dots && !away && (right > edge.right + 2 || left < edge.left - 2))
                            note("cut", `text: ${short(text)} is cut off (${place(box)})`);
                        if (!dots && !opens && HIDES.has(css.overflowY) && bottom > edge.bottom + 4)
                            note("cut", `text: ${short(text)} is cut off below (${place(box)})`);
                        inCard = false;
                        // What ends in dots here sticks out of nothing further out.
                        if (dots) [left, right] = [edge.left, edge.right];
                    }
                    if (SCROLLS.has(css.overflowX) || SCROLLS.has(css.overflowY)) scrolled = true;
                    if (
                        inCard &&
                        !scrolled &&
                        box.matches(".ots-card, button, a, td, th, li, [class*=card]") &&
                        css.display !== "inline" &&
                        (right > edge.right + 2 || left < edge.left - 2)
                    ) {
                        note(
                            "spills",
                            `text: ${short(text)} sticks out of its box (${place(box)})`,
                        );
                        inCard = false;
                    }
                }
                const lines = new Set(rects.map((r) => Math.round(r.top))).size;
                // A Chinese or Japanese letter is a word's worth, and twice as wide.
                const letters = [...text.trim()].reduce(
                    (n, one) =>
                        n +
                        (/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(one)
                            ? 2
                            : 1),
                    0,
                );
                // A name typed as one endless word has to be cut somewhere.
                const oneWord = text.split(/\s+/).some((word) => word.length > 20);
                if (lines >= 4 && letters / lines < 5 && !oneWord)
                    note(
                        "squeezed",
                        `text: ${short(text)} is squeezed to ${lines} lines (${place(el)})`,
                    );
                if (!floats)
                    drawn.push(
                        ...rects
                            .map((r) => ({ node, el, text, r: shown(line(r)) }))
                            .filter(({ r }) => r.width > 1 && r.height > 1),
                    );
            }
            drawn.sort((a, b) => a.r.top - b.r.top);
            for (let i = 0; i < drawn.length; i += 1)
                for (let j = i + 1; j < drawn.length; j += 1) {
                    const [a, b] = [drawn[i], drawn[j]];
                    if (b.r.top > a.r.bottom) break;
                    if (a.node === b.node) continue;
                    // A panel opened over the page covers the words under it: no clash.
                    if (a.el.closest("dialog[open]") !== b.el.closest("dialog[open]")) continue;
                    const across = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
                    const down = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
                    // Two lines set tight share a little of their leading: that is no clash.
                    if (across > 3 && down > Math.min(a.r.height, b.r.height) * 0.45)
                        note(
                            "overlaps",
                            `text: ${short(a.text)} is drawn over ${short(b.text)} (${place(a.el)})`,
                        );
                }
            return Object.values(found).flat();
        },
        { limit, scope, never: NEVER_SAID.source },
    );
}

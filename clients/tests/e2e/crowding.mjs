// What a person sees at a glance and a test of single parts misses: things to tap that overlap
// or crowd each other, words right against a button, buttons of different height side by side,
// icons off center, and content under a bar that stays put. Text cut off or drawn over other
// text is text-audit.mjs's.
//
// `crowdProblems(page)` measures the page as it is now (open the menu or fold first) and
// returns one line a fault. Numbers are CSS pixels.

/** The least room between two things to tap that are not one list or one group of choices. */
export const TAP_GAP = 8;

/* eslint-disable no-undef -- the function below runs in the page */
function measure({ scope, gap }) {
    const root = scope === null ? document.body : document.querySelector(scope);
    if (root === null) return [`crowding: nothing matches ${scope}`];
    const lines = [];
    const say = (kind, text) => lines.push(`${kind}: ${text}`);
    const px = (n) => Math.round(n * 10) / 10;
    const words = (e) =>
        (e.getAttribute("aria-label") ?? e.innerText ?? e.value ?? "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 32);
    const name = (e) => {
        const kind = e.classList?.[0];
        return `${e.tagName.toLowerCase()}${kind ? `.${kind}` : ""} "${words(e)}"`;
    };
    const style = (e) => getComputedStyle(e);
    const clips = (s) => /(hidden|clip|auto|scroll)/.test(`${s.overflowX} ${s.overflowY}`);

    // The part of a box a person can see: cut by every ancestor that hides what sticks out.
    const seen = (e, box = e.getBoundingClientRect()) => {
        let { left, right, top, bottom } = box;
        const own = style(e);
        let outside = own.position === "fixed";
        let place = own.position;
        for (let up = e.parentElement; up !== null && up !== document.body; up = up.parentElement) {
            const s = style(up);
            if (s.display === "none") return null;
            // An absolute box is only cut by the ancestors from its containing block up.
            const holds = s.position !== "static" || s.transform !== "none";
            if (!outside && clips(s) && (place !== "absolute" || holds)) {
                const b = up.getBoundingClientRect();
                left = Math.max(left, b.left);
                right = Math.min(right, b.right);
                top = Math.max(top, b.top);
                bottom = Math.min(bottom, b.bottom);
            }
            if (holds) place = s.position;
            if (s.position === "fixed") outside = true;
        }
        return right - left > 1 && bottom - top > 1 ? { left, right, top, bottom } : null;
    };
    // Rows pass right by a bar outside the box they scroll in: that is no crowding.
    const scroller = (e) => {
        for (let up = e.parentElement; up !== null && up !== document.body; up = up.parentElement)
            if (/(auto|scroll)/.test(style(up).overflowY) && up.scrollHeight > up.clientHeight + 1)
                return up;
        return null;
    };
    // The same for a line of text, dropped when less than half its height shows.
    const clipped = (e, r) => {
        const part = seen(e, r);
        if (part === null || part.bottom - part.top < r.height / 2) return null;
        return new DOMRect(part.left, part.top, part.right - part.left, part.bottom - part.top);
    };
    const shown = (e) =>
        e.checkVisibility?.({ opacityProperty: true, visibilityProperty: true }) !== false;
    const across = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left);
    const down = (a, b) => Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    const layer = (e) => {
        for (let up = e; up !== null && up !== document.body; up = up.parentElement) {
            const s = style(up);
            if (s.position === "fixed" || s.position === "sticky") return up;
            if (up.matches("dialog, [role=dialog]")) return up;
        }
        return null;
    };

    // A box drawn on its sides, not a row with a line above it.
    const boxed = (s) =>
        (parseFloat(s.borderLeftWidth) > 0 && !/, 0\)$/.test(s.borderLeftColor)) ||
        !/, 0\)$|transparent/.test(s.backgroundColor);

    // ---- things to tap
    const taps = [
        ...root.querySelectorAll(
            "a[href], button, select, summary, textarea, input:not([type=hidden]), [role=button], [role=tab]",
        ),
    ]
        // A checkbox or radio is hit anywhere on its label, and is often itself unseen.
        .map((e) =>
            e.matches("[type=checkbox], [type=radio]")
                ? (e.labels?.[0] ?? e.closest("label") ?? e)
                : e,
        )
        .filter(shown)
        .map((at) => {
            // A plain label often leaves its look to one box inside that fills it.
            const inside = [...at.children].find((child) => {
                const [whole, part] = [at.getBoundingClientRect(), child.getBoundingClientRect()];
                return (
                    boxed(style(child)) &&
                    part.width > whole.width * 0.9 &&
                    part.height > whole.height * 0.9
                );
            });
            const s = style(!boxed(style(at)) && inside ? inside : at);
            // A link among the words of a sentence may have a finger-high area over the next line.
            const inline =
                style(at).display === "inline" ||
                (at.matches("a, button") &&
                    [...at.parentElement.childNodes].some(
                        (node) => node.nodeType === 3 && /\w{2}/.test(node.data),
                    ));
            return { e: at, box: seen(at), inline, s, layer: layer(at), scroller: scroller(at) };
        })
        .filter(({ box }) => box !== null)
        .filter((tap, i, all) => all.findIndex((other) => other.e === tap.e) === i);
    // Neighbors of one list, menu, tab row or group of choices may touch: they read as one thing
    // and each is a full finger high. Anything else needs room.
    const drawn = ({ s }) =>
        (parseFloat(s.borderTopWidth) > 0 && !/, 0\)$/.test(s.borderTopColor)) ||
        !/, 0\)$|transparent/.test(s.backgroundColor);
    const oneList = (a, b) => {
        const rows = (e) => (e.closest("li, tr, [role=row], [role=listitem]") ?? e).parentElement;
        if (rows(a.e) !== rows(b.e) && a.e.parentElement !== b.e.parentElement) return false;
        // Rows of one list read as one thing, whether a row is a link or a button.
        const row = (t) => t.e.parentElement.matches("li");
        return a.e.tagName === b.e.tagName || (row(a) && row(b));
    };
    // Folds under each other, and the choices of one segmented control, are one thing.
    const joined = (a, b) => {
        const [p, q] = [a.e.parentElement, b.e.parentElement];
        if (a.e.matches("summary") && b.e.matches("summary"))
            return p.parentElement === q.parentElement;
        return p === q && p.matches("[role=group], [role=radiogroup], .ot-seg") && boxed(style(p));
    };
    for (let i = 0; i < taps.length; i += 1)
        for (let j = i + 1; j < taps.length; j += 1) {
            const [a, b] = [taps[i], taps[j]];
            if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
            // A row of This week opens its tab, and its players' pictures lie on top of it.
            if (a.e.matches(".otl-job-go, .ot-tap") && b.e.matches(".otl-job-go, .ot-tap")) {
                if (a.e.matches(".otl-job-go") !== b.e.matches(".otl-job-go")) continue;
                // The unseen edge around two pictures under each other may meet by a few pixels.
                if (down(a.box, b.box) <= 6) continue;
            }
            if (a.layer !== b.layer || a.scroller !== b.scroller) continue;
            // A player's picture opens him from anywhere in his row, over the row's own button,
            // and its finger-high edge lies under the next row's: a press there opens the next.
            if (a.e.matches(".ot-tap") || b.e.matches(".ot-tap")) continue;
            if (a.inline || b.inline) continue; // links in a sentence
            // A row that opens a tab is one button stretched under the others in it.
            const go = a.e.matches(".otl-job-go") ? a : b.e.matches(".otl-job-go") ? b : null;
            if (go?.e.parentElement.contains(a.e) && go.e.parentElement.contains(b.e)) continue;
            const x = across(a.box, b.box);
            const y = down(a.box, b.box);
            if (x > 1 && y > 1) {
                say("overlap", `${name(a.e)} and ${name(b.e)} by ${px(x)}x${px(y)}`);
                continue;
            }
            // Side by side, or one above the other: the gap between the facing edges.
            const room = x > 1 ? -y : y > 1 ? -x : Infinity;
            if (room >= gap - 0.5) continue;
            const big = ({ box }) => box.bottom - box.top >= 43.5 && box.right - box.left >= 24;
            if (oneList(a, b) && big(a) && big(b) && !(drawn(a) && drawn(b))) continue;
            if (joined(a, b)) continue;
            // A row of joined choices (no gap at all) is one control.
            if (oneList(a, b) && x <= 1 && Math.abs(room) <= 1.5) continue;
            say("tight", `${name(a.e)} and ${name(b.e)}: ${px(Math.max(0, room))} px`);
        }

    // ---- buttons in one row
    const parents = new Set(taps.map(({ e }) => e.parentElement));
    for (const parent of parents) {
        const row = taps.filter(
            (t) =>
                t.e.parentElement === parent && t.e.matches("button, a, select, input") && drawn(t),
        );
        for (let i = 1; i < row.length; i += 1) {
            const [a, b] = [row[i - 1].box, row[i].box];
            if (down(a, b) < 10 || across(a, b) > 1) continue;
            const off = Math.abs(a.bottom - a.top - (b.bottom - b.top));
            if (off > 1)
                say(
                    "uneven",
                    `${name(row[i - 1].e)} is ${px(a.bottom - a.top)} high beside ${name(row[i].e)} at ${px(b.bottom - b.top)}`,
                );
        }
    }

    // ---- icons: a lone picture in a control sits in its middle; beside words, at their height
    for (const { e, box } of taps) {
        if (e.matches(".ot-tap")) continue; // a picture with its team's logo in the corner
        const icons = [...e.querySelectorAll("svg, img")].filter(shown);
        if (icons.length !== 1) continue;
        const i = icons[0].getBoundingClientRect();
        if (i.width === 0 || i.width > 32) continue;
        // A name drawn by CSS (the League page's choice button) is words too.
        const lone = (e.innerText ?? "").trim() === "" && e.querySelector("[data-name]") === null;
        const offY = (i.top + i.bottom - box.top - box.bottom) / 2;
        const offX = (i.left + i.right - box.left - box.right) / 2;
        if (lone && (Math.abs(offX) > 1.5 || Math.abs(offY) > 1.5))
            say("off-center", `the icon of ${name(e)} by ${px(offX)}, ${px(offY)}`);
    }

    // ---- text
    const texts = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
        const e = node.parentElement;
        if (node.data.trim() === "" || e === null) continue;
        if (e.closest("script, style, title, option, noscript, svg, canvas")) continue;
        if (!shown(e)) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        const rects = [...range.getClientRects()]
            .filter((r) => r.width > 0.5 && r.height > 1)
            .map((r) => clipped(e, r))
            .filter((r) => r !== null);
        if (rects.length === 0) continue;
        const s = style(e);
        // Text only for a screen reader is cut to nothing on purpose.
        let quiet = false;
        for (let up = e; up !== null && up !== document.body; up = up.parentElement) {
            const b = up.getBoundingClientRect();
            const u = style(up);
            if ((b.width <= 1.5 || b.height <= 1.5) && clips(u)) quiet = true;
            if (u.clipPath !== "none" || (u.clip !== "auto" && u.position === "absolute"))
                quiet = true;
        }
        if (quiet) continue;
        texts.push({
            e,
            s,
            rects,
            whole: range.getBoundingClientRect(),
            text: node.data.replace(/\s+/g, " ").trim(),
            layer: layer(e),
            scroller: scroller(e),
        });
    }
    const ellipsis = (e) =>
        [e, e.parentElement].some((one) => style(one).textOverflow === "ellipsis");
    const quote = (t) => `"${t.text.slice(0, 40)}"`;
    // A glyph box includes the line's leading: measure from the letters.
    const letters = (r, s) => {
        const trim = Math.max(0, (r.height - parseFloat(s.fontSize) * 0.8) / 2);
        return { left: r.left, right: r.right, top: r.top + trim, bottom: r.bottom - trim };
    };
    for (const t of texts) {
        // A grey shape held for words on their way draws none: its see-through text only
        // gives the shape its size.
        if (t.e.closest("[data-wait]") !== null && /, 0\)$|transparent/.test(style(t.e).color))
            continue;
        // Words against the edge of the box drawn around them.
        for (let up = t.e; up !== null && up !== root; up = up.parentElement) {
            const u = style(up);
            if (!boxed(u) || u.display === "inline") continue;
            if (up.matches("td, th")) break; // a table's edge is its card's
            const b = up.getBoundingClientRect();
            const left = Math.min(...t.rects.map((r) => r.left)) - b.left;
            const right = b.right - Math.max(...t.rects.map((r) => r.right));
            const cut = t.whole.width > Math.max(...t.rects.map((r) => r.width)) + 1;
            if ((cut && t.rects.length === 1) || ellipsis(t.e)) break; // cut on purpose
            const filled = !/, 0\)$|transparent/.test(u.backgroundColor);
            const near = Math.min(
                filled || parseFloat(u.borderLeftWidth) > 0 ? left : Infinity,
                filled || parseFloat(u.borderRightWidth) > 0 ? right : Infinity,
            );
            if (b.width > 60 && b.height > 20 && near < 4 && near > -1)
                say("edge", `${quote(t)} is ${px(near)} px from the edge of ${name(up)}`);
            break;
        }
        // A button's or tab's few words on two lines, and a heading whose last line is one scrap.
        const control = t.e.closest("button, [role=tab]");
        const tops = [...new Set(t.rects.map((r) => Math.round(r.top)))];
        // Names in a list of choices, starting at the left, may take two.
        const short = control !== null && words(control).length < 24;
        const centered = control !== null && style(control).textAlign === "center";
        if (short && centered && drawn({ s: style(control) }) && tops.length > 1)
            say("wrapped", `${quote(t)} takes ${tops.length} lines in ${name(control)}`);
        if (t.e.matches("h1, h2, h3") && tops.length > 1) {
            const wide = tops.map((top) =>
                t.rects.reduce((sum, r) => sum + (Math.round(r.top) === top ? r.width : 0), 0),
            );
            if (wide.at(-1) < 0.2 * Math.max(...wide))
                say("wrapped", `${quote(t)} leaves one short word on its last line`);
        }
    }
    // A drawn control with other words right against it: a caption above a pill, a note below.
    for (const tap of taps) {
        if (!boxed(tap.s) || tap.inline) continue;
        for (const t of texts) {
            if (t.layer !== tap.layer || t.scroller !== tap.scroller) continue;
            if (tap.e.contains(t.e) || t.e.contains(tap.e)) continue;
            if (t.e.closest("a, button, summary, select") !== null && !t.e.closest("label")) {
                const other = t.e.closest("a, button, summary, select");
                if (other.contains(tap.e) || boxed(style(other))) continue;
            }
            for (const r of t.rects) {
                const box = letters(r, t.s);
                const x = across(tap.box, box);
                const y = down(tap.box, box);
                if (x > 2 && y > -5 && y <= 1)
                    say("crowded", `${quote(t)} is ${px(Math.max(0, -y))} px from ${name(tap.e)}`);
                else if (y > 2 && x > -5 && x <= 1)
                    say(
                        "crowded",
                        `${quote(t)} is ${px(Math.max(0, -x))} px beside ${name(tap.e)}`,
                    );
                else if (x > 2 && y > 1 && seen(t.e, r) !== null)
                    say("overlap", `${quote(t)} and ${name(tap.e)} by ${px(y)} px`);
                else continue;
                break;
            }
        }
    }
    return [...new Set(lines)];
}

/** What stays hidden under a bar that stays put when the page is scrolled to its end. */
function covered() {
    // To the very end first, in the same step as the measuring: a late answer can make the
    // page taller after an earlier scroll, and its foot would be measured under the bar.
    globalThis.scrollTo(0, document.documentElement.scrollHeight);
    const lines = [];
    const all = [...document.querySelectorAll("body *")];
    const bars = all.filter((e) => {
        const s = getComputedStyle(e);
        if (s.position !== "fixed" && s.position !== "sticky") return false;
        if (s.pointerEvents === "none") return false;
        const b = e.getBoundingClientRect();
        return b.height > 20 && b.width > innerWidth / 2 && b.height < innerHeight / 2;
    });
    for (const e of document.querySelectorAll(
        "a[href], button, select, summary, input, p, h1, h2, h3",
    )) {
        if (e.checkVisibility?.({ visibilityProperty: true, opacityProperty: true }) === false)
            continue;
        if (bars.some((bar) => bar.contains(e))) continue;
        // An open sheet lies over the whole page, the bars too.
        const sheet = e.closest("dialog:modal");
        const b = e.getBoundingClientRect();
        if (b.width < 2 || b.height < 2) continue;
        for (const bar of bars) {
            if (sheet !== null && !sheet.contains(bar)) continue;
            const r = bar.getBoundingClientRect();
            const y = Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top);
            const x = Math.min(b.right, r.right) - Math.max(b.left, r.left);
            // Only what can't be scrolled free: at the end of the page, under a bottom bar.
            if (x > 4 && y > 4 && r.top > innerHeight / 2)
                lines.push(
                    `covered: "${(e.innerText ?? "").replace(/\s+/g, " ").slice(0, 32)}" lies ${Math.round(y)} px under ${bar.tagName.toLowerCase()}.${bar.classList[0] ?? ""}`,
                );
        }
    }
    return [...new Set(lines)].slice(0, 6);
}
/* eslint-enable no-undef */

/** Every crowding fault on the page as it is now (or within `scope`, a selector). */
export async function crowdProblems(page, scope = null) {
    return page.evaluate(measure, { scope, gap: TAP_GAP });
}

/** Faults at the very end of the page: what a bar at the bottom covers for good. The first
 * scroll lets anything that answers to scrolling settle; `covered` scrolls again itself. */
export async function endProblems(page) {
    await page.evaluate(() => globalThis.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForTimeout(80);
    const found = await page.evaluate(covered);
    await page.evaluate(() => globalThis.scrollTo(0, 0));
    return found;
}

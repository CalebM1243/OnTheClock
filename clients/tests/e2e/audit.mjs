// The checks every page and panel state gets in the accessibility e2e tests: axe-core's
// WCAG 2.1 A and AA rules (and its best practices), the size of every control, that a
// page fits its screen's width, and that no chart label is drawn over another or cut
// off at the chart's edge. Shared by a11y.e2e.mjs and league-pages.e2e.mjs.
import { existsSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { extname, join, posix } from "node:path";

const axeSource = readFileSync(
    createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
    "utf8",
);
export const WAIT = 15_000;
/** The axe rules every screen is held to: WCAG 2.2 A and AA, and axe's best practices. */
export const AXE_RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];
const TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".woff2": "font/woff2",
    ".css": "text/css",
    ".json": "application/json",
};

/** For a check that looks at a page once it stands still: opening a tab or closing a player's
 * sheet then takes no 0.3 to 0.6 s of movement each time. player-view, page-fade and thumb
 * check the movement itself. */
export const CALM = { reducedMotion: "reduce" };
export const DESKTOP = { viewport: { width: 1440, height: 900 } };
export const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
export const SMALL_PHONE = {
    viewport: { width: 360, height: 780 },
    hasTouch: true,
    isMobile: true,
};

/** Waits for the page to have drawn what a walk taps or reads: no loading bars, at least one
 * control, and no control come or gone for half a second. Not for a quiet network: on a busy
 * runner that may never come in time, and says nothing about the page. */
export async function drawn(page, timeout = WAIT) {
    await page.waitForFunction(
        () => {
            const controls = document.querySelectorAll("button, a[href], input, select, summary");
            const count = controls.length;
            const now = globalThis.performance.now();
            if (globalThis.otcDrawn?.count !== count || document.querySelector(".ots-skel"))
                globalThis.otcDrawn = { count, since: now };
            return count > 0 && now - globalThis.otcDrawn.since >= 500;
        },
        undefined,
        { polling: 100, timeout },
    );
}

export function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

/** A folder served as it is, with index.html for any path that is no file. `under` is a
 * leading folder of the address that the files don't have (the server's "/app"). */
export function serve(folder, under = "") {
    const server = createServer((request, response) => {
        let path = posix.normalize(decodeURIComponent(new URL(request.url, "http://x").pathname));
        if (under !== "" && path.startsWith(`${under}/`)) path = path.slice(under.length);
        let file = join(folder, path);
        if (!file.startsWith(folder) || !existsSync(file) || !statSync(file).isFile())
            file = join(folder, path.endsWith("/") ? path : "", "index.html");
        if (!existsSync(file)) file = join(folder, "index.html");
        response.setHeader("content-type", TYPES[extname(file)] ?? "application/octet-stream");
        response.end(readFileSync(file));
    });
    return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

/** Layout problems of the page as it is now, as lines. `width` is the screen's width in
 * CSS pixels: a phone browser zooms a too-wide page out until it fits, which widens
 * `innerWidth` too, so the page is measured against the screen and not the window. */
export function layoutProblems(page, scope, width) {
    return page.evaluate(
        ({ scope, width }) => {
            const lines = [];
            const wide = Math.max(document.documentElement.scrollWidth, globalThis.innerWidth);
            if (scope === null && wide > width + 1)
                lines.push(`layout: the page is ${wide} px wide on a ${width} px screen`);
            // Content pushed off the left edge can't be scrolled to at all.
            if (scope === null)
                lines.push(
                    ...[...document.querySelectorAll("body *")]
                        .filter((element) => element.getBoundingClientRect().left < -1)
                        .filter(
                            // Not inside a row that scrolls sideways (the League page's tabs): a
                            // scrolled row hides its first items off the left, but they scroll back.
                            (element) => {
                                for (
                                    let box = element.parentElement;
                                    box !== null;
                                    box = box.parentElement
                                ) {
                                    const overflow = globalThis.getComputedStyle(box).overflowX;
                                    if (
                                        box !== document.body &&
                                        box !== document.documentElement &&
                                        (overflow === "auto" || overflow === "scroll")
                                    )
                                        return false;
                                }
                                return true;
                            },
                        )
                        .slice(0, 3)
                        .map(
                            (element) =>
                                `layout: a ${element.tagName.toLowerCase()} starts ${Math.round(-element.getBoundingClientRect().left)} px off the left edge`,
                        ),
                );
            lines.push(
                ...[...document.querySelectorAll(".ota-facts dd")]
                    .filter((dd) => dd.getBoundingClientRect().width < 120)
                    .map(
                        (dd) =>
                            `layout: "${dd.textContent.slice(0, 20)}" is squeezed to ${Math.round(dd.getBoundingClientRect().width)} px`,
                    ),
            );
            return lines;
        },
        { scope, width },
    );
}

/** Chart labels drawn over one another, or past the edge of their chart (where an SVG
 * cuts them off), as lines. Every visible <svg> on the page (or within `scope`). */
export function chartProblems(page, scope) {
    return page.evaluate((scope) => {
        const lines = [];
        const root = scope === null ? document : document.querySelector(scope);
        for (const svg of root?.querySelectorAll("svg") ?? []) {
            const frame = svg.getBoundingClientRect();
            if (frame.width === 0 || frame.height === 0) continue;
            const chart = svg.getAttribute("aria-label")?.slice(0, 40) ?? svg.id ?? "a chart";
            // A label's words, without the <title> tooltip some carry inside them.
            const words = (text) =>
                [...text.childNodes]
                    .filter((node) => node.nodeName.toLowerCase() !== "title")
                    .map((node) => node.textContent ?? "")
                    .join("")
                    .trim();
            const labels = [...svg.querySelectorAll("text")]
                .filter((text) => words(text) !== "")
                .map((text) => ({ text: words(text), box: text.getBoundingClientRect() }))
                .filter(({ box }) => box.width > 0);
            for (const { text, box } of labels) {
                const out = Math.max(
                    frame.left - box.left,
                    box.right - frame.right,
                    frame.top - box.top,
                    box.bottom - frame.bottom,
                );
                if (out > 1)
                    lines.push(`chart: "${text}" sticks ${Math.round(out)} px out of "${chart}"`);
            }
            for (let i = 0; i < labels.length; i += 1)
                for (let j = i + 1; j < labels.length; j += 1) {
                    const a = labels[i].box;
                    const b = labels[j].box;
                    const across = Math.min(a.right, b.right) - Math.max(a.left, b.left);
                    const down = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
                    // Glyph boxes include the line's leading: a little overlap is no clash.
                    if (across > 2 && down > Math.min(a.height, b.height) * 0.35)
                        lines.push(
                            `chart: "${labels[i].text}" and "${labels[j].text}" overlap in "${chart}"`,
                        );
                }
        }
        return lines.slice(0, 12);
    }, scope);
}

/** Every button, link and field too small to hit: 24 px, and 40 px high on a touch
 * screen. */
export function targetProblems(page, scope, touch) {
    return page.evaluate(
        ({ scope, touch }) =>
            [
                ...document.querySelectorAll(
                    `${scope ?? "body"} :is(button, a, select, summary, input)`,
                ),
            ]
                // A checkbox or radio inside its label is hit anywhere on the label, and a
                // player's picture anywhere on the row it opens him from (player/Tap.tsx).
                // "See both lineups" is hit anywhere on its matchup card.
                .map((element) => {
                    const over = element.matches("input[type=checkbox], input[type=radio]")
                        ? element.closest("label")
                        : element.matches('.ot-tap[data-alone="false"]')
                          ? element.closest(".ot-taps")
                          : element.matches("[data-both-lineups]")
                            ? element.closest(".otl-match")
                            : null;
                    const own = element.getBoundingClientRect();
                    const wide = over?.getBoundingClientRect() ?? own;
                    return [
                        element,
                        {
                            width: Math.max(own.width, wide.width),
                            height: Math.max(own.height, wide.height),
                        },
                    ];
                })
                .filter(([, box]) => box.width > 0)
                .filter(([, box]) => box.width < 24 || box.height < (touch ? 40 : 24))
                .map(
                    ([element, box]) =>
                        `target-size: ${element.tagName.toLowerCase()} "${(element.textContent ?? "").trim().slice(0, 24)}" is ${Math.round(box.width)}x${Math.round(box.height)}`,
                ),
        { scope, touch },
    );
}

/** Every fold (`summary` in the page frame) must show the shared mark: a ::before that is drawn,
 * 7 px wide, turned one way closed and the other open; on a touch screen it is 44 px high. */
export function foldProblems(page, scope, touch) {
    return page.evaluate(
        ({ scope, touch }) =>
            [...document.querySelectorAll(`${scope ?? "body"} .ots-frame summary`)]
                .filter((summary) => summary.getBoundingClientRect().width > 0)
                .flatMap((summary) => {
                    const label = (summary.textContent ?? "").trim().slice(0, 24);
                    const mark = globalThis.getComputedStyle(summary, "::before");
                    const found = [];
                    if (mark.content === "none" || mark.display === "none") {
                        found.push(`fold-mark: summary "${label}" shows no mark`);
                    } else if (Math.round(parseFloat(mark.width)) !== 7) {
                        found.push(`fold-mark: summary "${label}" mark is ${mark.width} wide`);
                    }
                    const height = summary.getBoundingClientRect().height;
                    if (touch && height < 44) {
                        found.push(
                            `fold-mark: summary "${label}" is ${Math.round(height)} px high`,
                        );
                    }
                    const details = summary.parentElement;
                    if (details instanceof HTMLDetailsElement) {
                        // The turn is animated; read it without the animation.
                        const style = document.createElement("style");
                        style.textContent = "summary::before { transition: none !important; }";
                        document.head.append(style);
                        const was = details.open;
                        const closed = globalThis.getComputedStyle(summary, "::before").transform;
                        details.open = !was;
                        const flipped = globalThis.getComputedStyle(summary, "::before").transform;
                        details.open = was;
                        style.remove();
                        if (closed === flipped) {
                            found.push(
                                `fold-mark: summary "${label}" mark does not turn when opened`,
                            );
                        }
                    }
                    return found;
                }),
        { scope, touch },
    );
}

/** Words still rising into place are half see-through: colors are read once they stand. */
export async function still(page) {
    await page.evaluate(() => {
        const ends = document
            .getAnimations()
            .filter((one) => one.effect?.getComputedTiming().endTime < 2_000)
            .map((one) => one.finished.catch(() => null));
        return Promise.race([Promise.all(ends), new Promise((done) => setTimeout(done, 2_000))]);
    });
}

/** The phone's bottom bar, the League tabs and "Open Sleeper" stay put as the page scrolls, and
 * axe's target-size rule (WCAG 2.2) counts what is under them at this moment as too small.
 * Scrolling brings it out, so they are put back in their place before axe looks. */
export function unpin(page) {
    return page.addStyleTag({
        content: ".otl-stick, .ot-bar, .otl-go, .cs-jump { position: static !important; }",
    });
}

/** axe's findings on the page as it is now (within `scope`, or the whole page). */
export async function axeProblems(page, scope) {
    await still(page);
    await unpin(page);
    await page.addScriptTag({ content: axeSource });
    const result = await page.evaluate(
        ({ scope, rules }) =>
            globalThis.axe.run(scope ? document.querySelector(scope) : document, {
                runOnly: rules,
            }),
        { scope, rules: AXE_RULES },
    );
    return result.violations.flatMap((violation) =>
        violation.nodes.map((node) => `${violation.id} at ${node.target.join(" ")}`),
    );
}

/** Every check on the page as it is now. */
export async function pageProblems(page, scope, device) {
    return [
        ...(await layoutProblems(page, scope, device.viewport.width)),
        ...(await chartProblems(page, scope)),
        ...(await axeProblems(page, scope)),
        ...(await targetProblems(page, scope, device.hasTouch === true)),
        ...(await foldProblems(page, scope, device.hasTouch === true)),
    ];
}

/** The findings on `url` (within `selector`, or the whole page), as lines.
 * `prepare(page)` runs before the page loads (to answer its API calls), `act(page)`
 * after (to fill in a form). */
export async function audit(browser, url, device, selector, prepare = null, act = null) {
    const page = await browser.newPage(device);
    page.setDefaultTimeout(WAIT);
    try {
        if (prepare !== null) await prepare(page);
        await page.goto(url);
        await page.waitForTimeout(250);
        if (act !== null) await act(page);
        return await pageProblems(page, selector, device);
    } finally {
        await page.close();
    }
}

/** Runs the jobs given to it, at most `count` at a time, in the order given. */
export function lanes(count) {
    let free = count;
    const waiting = [];
    return async (job) => {
        if (free > 0) free -= 1;
        else await new Promise((resolve) => waiting.push(resolve));
        try {
            return await job();
        } finally {
            const next = waiting.shift();
            if (next) next();
            else free += 1;
        }
    };
}

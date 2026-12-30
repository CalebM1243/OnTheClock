// Every page of the built site has the same one-line header with the menu, and the same
// footer, on a phone and on a desktop. Pages with a script build both with the shared
// `PageHeader`/`SiteFooter`; the build draws the same two into the guide, privacy
// and terms pages, which read without script.
//
//   npm run build:dashboard && node tests/e2e/site-frame.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const PAGES = [
    "/",
    "/practice/",
    "/keepers/",
    "/board/",
    "/rookies/",
    "/league/",
    "/scouting/",
    "/dynasty/",
    "/stats/",
    "/strategies/",
    "/cheatsheet/",
    "/today/",
    "/player-stats/",
    "/injuries/",
    "/trending/",
    "/rankings/",
    "/teams/",
    "/schedule/",
    "/standings/",
    "/rewind/",
    "/survivor/",
    "/draft-order/",
    "/scoring/",
    "/account/",
    "/guide/",
    "/privacy/",
    "/terms/",
    "/new/",
];
const HEADER_MAX = 60;
/** An Android phone with its text at 130% is about this narrow in CSS pixels. */
const NARROW_PHONE = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };
/** The page itself is up, in place of the first screen the build drew. */
const running = (page) =>
    page.waitForFunction(() => document.querySelector("#app [data-boot]") === null);

/** The links in the row of pages under the header (Prep and Players: 6, How it did: 3), by page. */
const ROWS = {
    "/board/": 6,
    "/rookies/": 6,
    "/practice/": 6,
    "/keepers/": 6,
    "/scouting/": 6,
    "/cheatsheet/": 6,
    "/today/": 6,
    "/player-stats/": 6,
    "/injuries/": 6,
    "/trending/": 6,
    "/rankings/": 6,
    "/teams/": 6,
    "/stats/": 3,
    "/strategies/": 3,
    "/rewind/": 3,
};

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** What one page shows, as problems. `phone`: the width is the 720 px of the menu button. */
async function problemsOf(browser, base, path, [device, settings]) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    const errors = [];
    page.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
    await page.route("**/auth/me", (route) =>
        json(route, { google: false, signedIn: false, email: null }),
    );
    await page.route("**/api/**", (route) => json(route, [], 401));
    // A stranger gets the front page at "/", which has no site menu; this checks the draft
    // page's frame, so the browser has a saved key, as a returning person's does.
    await page.addInitScript(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "e2e-token-0123456789", draftId: null, slots: {} }),
        ),
    );
    const lines = [];
    try {
        await page.goto(`${base}${path}`);
        await running(page);
        const phone = settings.viewport.width <= 720;
        const menu = page
            .locator(phone ? ".ot-bar a, .site-tabs a" : ".ot-sitenav-list a, .site-row a")
            .first();
        await menu.waitFor();
        // "Your past draft" joins the How it did row when its answer is in, a moment after the page.
        await page
            .waitForFunction(
                (count) => document.querySelectorAll(".ots-pages a").length === count,
                ROWS[path] ?? 0,
                { timeout: 5000 },
            )
            .catch(() => undefined); // said below, with the number found
        const found = await page.evaluate(
            ({ phone }) => {
                const visible = (e) => {
                    const box = e.getBoundingClientRect();
                    return box.width > 0 && box.height > 0;
                };
                const links = (selector) =>
                    [...document.querySelectorAll(selector)].filter(visible).length;
                const header = document.querySelector(".ots-header, .site-bar");
                const out = {
                    header:
                        header === null ? null : Math.round(header.getBoundingClientRect().height),
                    footer: links("footer a"),
                    menuLinks: phone ? 0 : links(".ot-sitenav-list a, .site-row a"),
                    barLinks: links(".ot-bar a, .site-tabs a"),
                    row: links(".ots-pages a"),
                    rowLines: new Set(
                        [...document.querySelectorAll(".ots-pages a")].map((e) =>
                            Math.round(e.getBoundingClientRect().top),
                        ),
                    ).size,
                    rowWide: Math.max(
                        0,
                        ...[...document.querySelectorAll(".ots-pages")].map(
                            (e) => e.scrollWidth - e.clientWidth,
                        ),
                    ),
                    // clientWidth, not innerWidth: a phone's innerWidth grows to fit the content.
                    wide:
                        document.documentElement.scrollWidth - document.documentElement.clientWidth,
                    // The page's name after "Handcuff /" must show whole (not "l…").
                    nameCut: [...document.querySelectorAll(".ots-header h1 span")]
                        .filter((e) => e.scrollWidth > e.clientWidth + 1)
                        .map((e) => e.textContent),
                    cut: [...document.querySelectorAll("button, a")]
                        .filter((e) => visible(e))
                        .filter(
                            (e) =>
                                e.scrollWidth > e.clientWidth + 1 ||
                                e.scrollHeight > e.clientHeight + 1,
                        )
                        .filter((e) => !e.closest("select, .ots-tabs, .ot-tabbar"))
                        .map((e) => (e.textContent ?? "").trim().slice(0, 30)),
                };
                return out;
            },
            { phone },
        );
        if (found.header === null) lines.push("no header");
        else if (phone && found.header > HEADER_MAX)
            lines.push(`the header is ${found.header} px high on a phone, over ${HEADER_MAX}`);
        if (found.footer < 3) lines.push(`the footer has ${found.footer} links, not 3`);
        if (phone && found.barLinks !== 5) lines.push(`the bar has ${found.barLinks} links, not 5`);
        if (!phone && found.barLinks !== 0) lines.push("the bar shows on a computer");
        if (!phone && found.menuLinks < 5)
            lines.push(`the menu shows ${found.menuLinks} links, not 5`);
        const rowExpected = ROWS[path] ?? 0;
        if (found.row !== rowExpected)
            lines.push(`the row of pages has ${found.row} links, expected ${rowExpected}`);
        // A wider font than this machine's can wrap the row to a second line: fine, but not 3.
        if (found.rowLines > 2) lines.push(`the row of pages wraps onto ${found.rowLines} lines`);
        if (found.rowWide > 1) lines.push("the row of pages scrolls sideways");
        if (found.wide > 1) lines.push(`the page is ${found.wide} px wider than the screen`);
        if (found.nameCut.length > 0)
            lines.push(`the page's name is cut in the header: ${found.nameCut.join(", ")}`);
        if (found.cut.length > 0) lines.push(`text cut off in: ${found.cut.join(", ")}`);
        if (phone) {
            // At the foot of the page nothing hides under the bar.
            const under = await page.evaluate(() => {
                globalThis.scrollTo(0, document.documentElement.scrollHeight);
                const bar = document.querySelector(".ot-bar, .site-tabs").getBoundingClientRect();
                return [...document.querySelectorAll("footer a")]
                    .filter((e) => e.getBoundingClientRect().bottom > bar.top + 1)
                    .map((e) => e.textContent.trim());
            });
            if (under.length > 0) lines.push(`under the bar: ${under.join(", ")}`);
        }
    } catch (error) {
        lines.push(`could not check: ${error.message}`);
    }
    await page.close();
    return [...errors, ...lines].map((line) => `${path} ${device}: ${line}`);
}

/** The top of the app stays still (#1308): on a computer the logo starts and the menu
 * ends at the same place on every page. */
async function jumps(browser, base) {
    const page = await browser.newPage(DESKTOP);
    await page.route("**/auth/me", (route) => json(route, { google: false, signedIn: false }));
    await page.route("**/api/**", (route) => json(route, [], 401));
    const places = new Map();
    for (const path of [...PAGES.filter((p) => p !== "/"), "/extension/"]) {
        await page.goto(`${base}${path}`);
        await running(page);
        await page.locator(".ots-header, .site-bar").first().waitFor();
        const at = await page.evaluate(() => {
            const header = document.querySelector(".ots-header, .site-bar");
            const ends = [...header.querySelectorAll("a, button")]
                .filter((e) => e.checkVisibility())
                .map((e) => e.getBoundingClientRect().right);
            const logo = header.querySelector("svg").getBoundingClientRect().left;
            return `logo at ${Math.round(logo)}, menu ends at ${Math.round(Math.max(...ends))}`;
        });
        places.set(at, [...(places.get(at) ?? []), path]);
    }
    await page.close();
    if (places.size === 1) return [];
    return [`the header moves between pages: ${JSON.stringify([...places])}`];
}

/** One page top (#1384): one `h1`, every visible one 32 px and at the same left edge on a
 * phone, titles and the row of pages at one height, and only sizes from the scale on
 * the pages without a script. */
async function tops(browser, base) {
    const page = await browser.newPage(PHONE);
    await page.route("**/auth/me", (route) => json(route, { google: false, signedIn: false }));
    await page.route("**/api/**", (route) => json(route, [], 401));
    await page.addInitScript(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "e2e-token-0123456789", draftId: null, slots: {} }),
        ),
    );
    const lines = [];
    const rows = new Map();
    const heights = new Set();
    for (const path of [...PAGES, "/extension/"]) {
        await page.goto(`${base}${path}`);
        await running(page);
        await page.locator("h1").first().waitFor({ state: "attached" });
        const found = await page.evaluate(() => {
            const titles = [...document.querySelectorAll("h1")];
            const shown = titles.filter((e) => e.getBoundingClientRect().width > 1);
            const row = document.querySelector(".ots-pages");
            const sizes = new Set();
            const texts = document.createTreeWalker(document.body, 4);
            while (texts.nextNode()) {
                const parent = texts.currentNode.parentElement;
                if (texts.currentNode.textContent.trim() === "" || !parent.checkVisibility())
                    continue;
                sizes.add(
                    Math.round(parseFloat(globalThis.getComputedStyle(parent).fontSize) * 10) / 10,
                );
            }
            return {
                count: titles.length,
                shown: shown.map((e) => ({
                    size: parseFloat(globalThis.getComputedStyle(e).fontSize),
                    left: Math.round(e.getBoundingClientRect().left),
                    top: Math.round(e.getBoundingClientRect().top),
                })),
                row:
                    row === null
                        ? null
                        : {
                              name: row.getAttribute("aria-label"),
                              top: Math.round(row.getBoundingClientRect().top),
                          },
                sizes: [...sizes],
            };
        });
        if (found.count !== 1) lines.push(`${path}: ${found.count} h1 headings`);
        for (const title of found.shown)
            if (title.size !== 32 || title.left !== 12)
                lines.push(`${path}: the title is ${title.size} px at ${title.left}`);
        if (found.row === null) for (const title of found.shown) heights.add(title.top);
        if (found.row !== null)
            rows.set(found.row.name, (rows.get(found.row.name) ?? new Set()).add(found.row.top));
        if (["/guide/", "/privacy/", "/terms/"].includes(path)) {
            const odd = found.sizes.filter((n) => ![12, 13, 15, 20, 24, 32, 40].includes(n));
            if (odd.length > 0) lines.push(`${path}: text off the scale: ${odd.join(", ")}`);
        }
    }
    await page.close();
    if (heights.size > 1)
        lines.push(`titles without a row of pages sit at ${[...heights].join(" and ")} px`);
    for (const [name, at] of rows)
        if (at.size > 1) lines.push(`the row of ${name} sits at ${[...at].join(" and ")} px`);
    return lines;
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        const problems = [];
        for (const path of PAGES)
            for (const device of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
                ["360px", SMALL_PHONE],
                ["320px", NARROW_PHONE],
            ])
                problems.push(...(await problemsOf(browser, base, path, device)));
        // Practice's choices (who picks, and with a league chosen what to practice with) fit
        // their buttons at 360 px.
        const page = await browser.newPage(SMALL_PHONE);
        await page.route("**/auth/me", (route) => json(route, { google: false, signedIn: false }));
        await page.route("**/api/**", (route) => json(route, [], 401));
        await page.goto(`${base}/practice/`);
        const modes = page.locator(".otp-modes label");
        await modes.first().waitFor();
        const cut = await modes.evaluateAll((all) =>
            all
                .filter(
                    (e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1,
                )
                .map((e) => e.textContent),
        );
        if (cut.length > 0) problems.push(`practice: choices cut off: ${cut.join(", ")}`);
        check(
            (await page
                .getByRole("radiogroup", { name: "Who makes the picks" })
                .getByRole("radio")
                .count()) === 2,
            "practice asks who makes the picks",
        );
        check(
            (await page
                .getByRole("radiogroup", { name: "Who makes the picks" })
                .getByRole("radio")
                .count()) === 2,
            "practice asks who makes the picks",
        );
        // Windows high contrast marks the chosen tab by its underline; "Increase contrast"
        // brightens the grey notes (here on any page, with a stand-in tab bar).
        await page.emulateMedia({ forcedColors: "active", contrast: "more" });
        await page.goto(`${base}/board/`);
        const looks = await page.evaluate(() => {
            const bar = document.createElement("div");
            bar.className = "ot-tabbar";
            for (const label of ["a", "b"]) {
                const button = document.createElement("button");
                button.textContent = label;
                if (label === "a") button.setAttribute("aria-pressed", "true");
                bar.append(button);
            }
            document.body.append(bar);
            const [chosen, other] = [...bar.querySelectorAll("button")].map(
                (e) => globalThis.getComputedStyle(e).borderBottomColor,
            );
            const root = globalThis.getComputedStyle(document.documentElement);
            return {
                chosen,
                other,
                muted: root.getPropertyValue("--ot-muted"),
                text2: root.getPropertyValue("--ot-text-2"),
            };
        });
        check(
            looks.chosen !== looks.other,
            `with forced colors the chosen tab's underline differs from the others (${looks.chosen} / ${looks.other})`,
        );
        check(
            looks.muted === looks.text2 && looks.muted !== "",
            `with more contrast the muted text uses the brighter colour (${looks.muted})`,
        );
        await page.close();
        problems.push(...(await jumps(browser, base)));
        problems.push(...(await tops(browser, base)));
        if (problems.length > 0) {
            for (const line of problems) console.error(line);
            throw new Error(`e2e: ${problems.length} problems with the site frame`);
        }
        check(true, `${PAGES.length} pages x 4 screens have the one-line header, menu and footer`);
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error.message);
        process.exit(1);
    });

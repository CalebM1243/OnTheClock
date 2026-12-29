// Every button, fold and tab, pressed once with the keyboard on a freshly opened page (#1209).
// Focus must not end on the page's body: a person who types would have to start over from the
// top. Links are left out, and so is a press that leaves the page.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/focus-sweep.e2e.mjs
//
// The screens are screens.mjs's. Nothing reaches the internet: every call is answered here.
// Every wait has a limit and the run stops after seven minutes (it took over five on CI,
// 12-28; scripts/run-e2e.mjs gives the file a little longer than that).
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, WAIT, check, drawn, lanes, serve } from "./audit.mjs";
import { SCREENS, answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after seven minutes, giving up");
    process.exit(2);
}, 420_000);

/** Every other screen: the whole list in one file ran past its seven minutes on a loaded
 * runner (12-28). focus-sweep-2.e2e.mjs takes the screens in between, as a file of its own
 * in a job of its own; a control on the page's frame is then pressed once in each. */
const HALF = Number(process.env.OTC_SWEEP_HALF ?? 0);

const CONTROLS = "button, summary, [role=button], [role=tab], input[type=checkbox]";
/** At most this many controls that look alike are pressed on one screen. */
const ALIKE = 2;

/** How long a page may take to load and go quiet. Longer than one action's limit (WAIT): a
 * screen asks for a few hundred files, every one handled by this one Node process, and on a
 * loaded runner, with other checks beside this one, that passed 15 s (12-28). A page that
 * never goes quiet still fails. */
const LOAD = 45_000;

/** Presses that may drop focus, each with its reason. A control is named as the sweep prints it. */
const ALLOWED = [];

/** The controls on the page as it is, each with where it is in the list and what it is called. */
const listed = (page) =>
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

async function open(browser, bases, screen) {
    const page = await browser.newPage(DESKTOP);
    page.setDefaultTimeout(WAIT);
    await answers(page);
    try {
        const address = `${screen.panel ? bases.demo : bases.dashboard}${screen.path}`;
        await page.goto(address, { timeout: LOAD });
        await screen.act?.(page);
        await drawn(page, LOAD);
    } catch (error) {
        throw new Error(`${screen.name} did not open: ${error.message}`, { cause: error });
    }
    return page;
}

/** Presses one control; true when focus is on something afterwards, or the page was left. */
async function press(page, { at }) {
    const control = page.locator(CONTROLS).nth(at);
    await control.focus();
    const from = new URL(page.url()).pathname;
    const checkbox = await control.evaluate((e) => e.matches("input[type=checkbox]"));
    // The page counts as drawn from the press on, not from when it opened.
    await page.evaluate(() => delete globalThis.otcDrawn);
    await page.keyboard.press(checkbox ? "Space" : "Enter");
    // What the press asks for has come once the network is quiet. A busy runner may never report
    // that (see `drawn`): then the page has to have stopped changing.
    await page.waitForLoadState("networkidle", { timeout: 5_000 }).catch(() => drawn(page, LOAD));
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
function pick(controls, framed) {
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

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"), "/app");
    const bases = {
        demo: `http://127.0.0.1:${demo.address().port}`,
        dashboard: `http://127.0.0.1:${dashboard.address().port}`,
    };
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const lane = lanes(4);
        const framed = new Set();
        const lost = [];
        const jobs = [];
        let pressed = 0;
        for (const screen of SCREENS.filter((_, at) => at % 2 === HALF)) {
            const first = await open(browser, bases, screen);
            const controls = pick(await listed(first), framed);
            await first.close();
            for (const control of controls) {
                const name = `${screen.name}: "${control.words}" (${control.kind})`;
                if (ALLOWED.some((one) => name.startsWith(one.control))) continue;
                pressed += 1;
                jobs.push(
                    lane(async () => {
                        const page = await open(browser, bases, screen);
                        try {
                            if (!(await press(page, control))) lost.push(`${name} drops focus`);
                        } catch (error) {
                            lost.push(`${name} could not be pressed: ${error.message}`);
                        } finally {
                            await page.close();
                        }
                    }),
                );
            }
        }
        await Promise.all(jobs);
        check(
            lost.length === 0,
            `${pressed} controls keep the keyboard's place${lost.length ? `:\n  ${lost.sort().join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });

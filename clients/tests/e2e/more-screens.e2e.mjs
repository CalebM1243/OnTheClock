// The pages that screens.mjs leaves out (more-answers.mjs), filled with made-up answers and
// asked what every-screen.e2e.mjs and focus-sweep.e2e.mjs ask of the others:
//
// 1. in a Windows contrast theme, the chosen one of every group of choices looks different,
//    and every bar and meter can still be seen;
// 2. one h1, no skipped heading level, and no two fields with the same name;
// 3. nothing goes on moving for someone who asked for less motion;
// 4. every button, fold and tab, pressed with the keyboard, leaves the keyboard somewhere.
//
//   npm run build:dashboard && node tests/e2e/more-screens.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit and the run stops after seven minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, DESKTOP, PHONE, WAIT, check, drawn, lanes, serve } from "./audit.mjs";
import { MORE_SCREENS, openMore } from "./more-answers.mjs";
import { barProblems, chosenProblems, nameProblems, titleProblems } from "./screen-problems.mjs";
import { listed, pick, press } from "./sweep.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after seven minutes, giving up");
    process.exit(2);
}, 420_000);

const LOAD = 45_000;
/** At most this many at once. */
const LANES = 4;

/** Runs inside the page: what still moves, for longer than a short fade. */
function movingProblems() {
    return document
        .getAnimations()
        .filter((one) => {
            const time = one.effect?.getComputedTiming();
            return one.playState === "running" && (time.duration > 200 || time.iterations > 1);
        })
        .map(
            (one) =>
                `motion: ${one.animationName ?? one.constructor.name} on .${one.effect.target?.className}`,
        );
}

async function open(browser, base, screen, options) {
    const page = await browser.newPage(options);
    page.setDefaultTimeout(WAIT);
    try {
        await openMore(page, base, screen, { timeout: LOAD });
        await drawn(page, LOAD);
        await page.waitForFunction(() => !document.querySelector(".ots-skel"));
        return page;
    } catch (error) {
        await page.close();
        throw new Error(`did not open: ${error.message.split("\n")[0]}`, { cause: error });
    }
}

/** 1 to 3, in a contrast theme on a desktop, and without one on a phone. */
async function look(browser, base, screen, device, forced) {
    const where = `${screen.name} (${device === PHONE ? "phone" : "desktop"})`;
    try {
        const page = await open(browser, base, screen, {
            ...device,
            ...CALM,
            forcedColors: forced,
        });
        try {
            const found = [
                ...(await page.evaluate(titleProblems)),
                ...(await page.evaluate(nameProblems)),
                ...(await page.evaluate(movingProblems)),
            ];
            if (forced === "active") {
                found.push(...(await page.evaluate(chosenProblems)));
                found.push(...(await page.evaluate(barProblems)));
            }
            return [...new Set(found)].map((line) => `${where}: ${line}`);
        } finally {
            await page.close();
        }
    } catch (error) {
        return [`${where}: ${error.message}`];
    }
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"), "/app");
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const lane = lanes(LANES);
        const framed = new Set();
        const problems = [];
        const presses = [];
        let pressed = 0;
        const looks = MORE_SCREENS.flatMap((screen) =>
            [
                [DESKTOP, "active"],
                [PHONE, "none"],
            ].map(([device, forced]) =>
                lane(async () => {
                    problems.push(...(await look(browser, base, screen, device, forced)));
                }),
            ),
        );
        for (const screen of MORE_SCREENS) {
            const first = await lane(async () => {
                try {
                    const page = await open(browser, base, screen, DESKTOP);
                    const controls = pick(await listed(page), framed);
                    await page.close();
                    return controls;
                } catch (error) {
                    problems.push(`${screen.name}: ${error.message}`);
                    return [];
                }
            });
            for (const control of first) {
                const name = `${screen.name}: "${control.words}" (${control.kind})`;
                pressed += 1;
                presses.push(
                    lane(async () => {
                        try {
                            const page = await open(browser, base, screen, DESKTOP);
                            try {
                                if (!(await press(page, control, LOAD)))
                                    problems.push(`${name} drops focus`);
                            } finally {
                                await page.close();
                            }
                        } catch (error) {
                            problems.push(`${name} could not be pressed: ${error.message}`);
                        }
                    }),
                );
            }
        }
        await Promise.all([...looks, ...presses]);
        check(
            problems.length === 0,
            `${MORE_SCREENS.length} more screens, ${pressed} controls pressed${problems.length ? `:\n  ${problems.sort().join("\n  ")}` : ""}`,
        );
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
        console.error(error);
        process.exit(1);
    });

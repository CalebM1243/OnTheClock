/**
 * Nothing you can tap in the open phone menu, or in the footer, overlaps another or sits
 * closer than 8 px to it: at every phone width, and with larger text.
 */
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const GAP = 8;

/** Pairs of tappable things closer than GAP px, as "a / b". */
const crowded = ({ selector, gap }) => {
    const boxes = [...document.querySelectorAll(selector)]
        .map((el) => ({ name: el.textContent.trim(), box: el.getBoundingClientRect() }))
        .filter(({ box }) => box.width > 0 && box.height > 0);
    const found = [];
    for (let i = 0; i < boxes.length; i += 1)
        for (let j = i + 1; j < boxes.length; j += 1) {
            const [a, b] = [boxes[i].box, boxes[j].box];
            const apart = Math.max(
                a.left - b.right,
                b.left - a.right,
                a.top - b.bottom,
                b.top - a.bottom,
            );
            if (apart < gap - 0.5)
                found.push(`${boxes[i].name} / ${boxes[j].name}: ${apart.toFixed(1)} px`);
        }
    return boxes.length < 2 ? ["nothing to measure"] : found;
};

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const browser = await chromium.launch(
        process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
    );
    try {
        for (const width of [320, 360, 390, 430])
            for (const larger of [false, true]) {
                const page = await browser.newPage({ ...PHONE, viewport: { width, height: 844 } });
                await page.goto(`http://127.0.0.1:${server.address().port}/league/`);
                if (larger)
                    await page.addStyleTag({
                        content: ":root:root:root { --ot-text-sm: 20px; --ot-text-base: 22px; }",
                    });
                await page.getByRole("button", { name: "Menu" }).click();
                const where = `${width} px${larger ? ", larger text" : ""}`;
                const menu = await page.evaluate(crowded, {
                    selector: ".ot-sitenav-list a, .ot-sitenav-list .ot-theme-opt",
                    gap: GAP,
                });
                check(menu.length === 0, `menu at ${where}: nothing crowded ${menu.join("; ")}`);
                const out = await page.evaluate(
                    (wide) => document.documentElement.scrollWidth > wide + 1,
                    width,
                );
                check(!out, `menu at ${where}: nothing sticks out sideways`);
                await page.close();
            }
        // The footer's copy of the switch, above its links, on a computer.
        const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
        await page.goto(`http://127.0.0.1:${server.address().port}/league/`);
        const foot = await page.evaluate(crowded, {
            selector: ".ot-theme-foot .ot-theme-opt",
            gap: GAP,
        });
        check(foot.length === 0, `footer switch: nothing crowded ${foot.join("; ")}`);
        const apart = await page.evaluate(
            () =>
                document.querySelector(".ot-sitefoot > a").getBoundingClientRect().top -
                document.querySelector(".ot-theme-foot").getBoundingClientRect().bottom,
        );
        check(apart >= GAP, `footer: the switch is ${apart.toFixed(1)} px above the links`);
        await page.close();
    } finally {
        await browser.close();
        server.close();
    }
}

await main();
console.log("e2e: passed");

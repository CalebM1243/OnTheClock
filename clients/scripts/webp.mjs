// Saves pictures as WebP, about 40% smaller than the same picture as JPEG. Playwright only
// writes PNG and JPEG, so the browser that took the picture also turns it into WebP.
//
// Turn pictures that are already saved into WebP (the old file is kept):
//
//     node scripts/webp.mjs src/dashboard/guide/img/new-picture.png
//
// Needs Chromium (OTC_CHROMIUM names a binary).
/* global createImageBitmap, fetch -- used inside the browser */
import { readFileSync, writeFileSync } from "node:fs";

import { chromium } from "playwright-core";

/** High enough that small words in a picture stay as sharp as they were. */
const QUALITY = 0.86;

/** Writes the picture in `bytes` (PNG or JPEG) to `file` as WebP, in a new page of `browser`
 * (or of a browser context). */
export async function saveWebp(browser, bytes, file) {
    const page = await browser.newPage();
    try {
        const base64 = await page.evaluate(
            async ([data, quality]) => {
                const picture = await createImageBitmap(await (await fetch(data)).blob());
                const canvas = document.createElement("canvas");
                canvas.width = picture.width;
                canvas.height = picture.height;
                canvas.getContext("2d").drawImage(picture, 0, 0);
                return canvas.toDataURL("image/webp", quality).split(",")[1];
            },
            [
                `data:image/${isPng(bytes) ? "png" : "jpeg"};base64,${bytes.toString("base64")}`,
                QUALITY,
            ],
        );
        writeFileSync(file, Buffer.from(base64, "base64"));
    } finally {
        await page.close();
    }
}

const isPng = (bytes) => bytes[0] === 0x89;

if (import.meta.url === `file://${process.argv[1]}`) {
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        for (const file of process.argv.slice(2)) {
            const to = file.replace(/\.\w+$/, ".webp");
            await saveWebp(browser, readFileSync(file), to);
            console.log(`wrote ${to}`);
        }
    } finally {
        await browser.close();
    }
}

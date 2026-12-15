// The extension's icon: the dashboard's clock mark (an amber ring and two hands on
// the panel's dark colour, the same drawing as the pages' favicon) drawn at each size
// Chrome asks for. Drawn here in code, not in an image editor, so it is the same on
// every machine and a test can check the checked-in files are what this draws.
//
//     node scripts/icons.mjs          # writes src/extension/icons/icon-<size>.png
//
// The Chrome Web Store wants the 128 px icon's artwork 96 px across with 16 px of
// transparent space around it; the small toolbar sizes fill their square.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { encodePng } from "./png.mjs";

export const ICON_SIZES = [16, 32, 48, 128];
export const AMBER = [0xff, 0xb2, 0x24];
export const DARK = [0x0f, 0x13, 0x18];

/** Transparent space around the artwork, in pixels, at each size. */
export function paddingFor(size) {
    return size === 128 ? 16 : size >= 48 ? 2 : 0;
}

function segmentDistance(px, py, ax, ay, bx, by) {
    const dx = bx - ax;
    const dy = by - ay;
    const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** The colour at a point of the 24-unit drawing (the favicon's own coordinates), or
 * null outside it. */
function colourAt(x, y) {
    const half = 1.2; // half the stroke width
    const r = Math.hypot(x - 12, y - 12);
    if (r > 10 + half) return null;
    if (r >= 10 - half) return AMBER;
    if (
        segmentDistance(x, y, 12, 6.5, 12, 12) <= half ||
        segmentDistance(x, y, 12, 12, 15.5, 14.2) <= half
    )
        return AMBER;
    return DARK;
}

/** RGBA pixels of the icon at `size`, each pixel the average of 8 x 8 samples. */
export function drawIcon(size) {
    const pad = paddingFor(size);
    const art = size - 2 * pad;
    const scale = 24 / art;
    const samples = 8;
    const pixels = Buffer.alloc(size * size * 4);
    for (let py = 0; py < size; py += 1)
        for (let px = 0; px < size; px += 1) {
            let red = 0;
            let green = 0;
            let blue = 0;
            let covered = 0;
            for (let sy = 0; sy < samples; sy += 1)
                for (let sx = 0; sx < samples; sx += 1) {
                    const x = (px - pad + (sx + 0.5) / samples) * scale;
                    const y = (py - pad + (sy + 0.5) / samples) * scale;
                    const colour = colourAt(x, y);
                    if (colour === null) continue;
                    red += colour[0];
                    green += colour[1];
                    blue += colour[2];
                    covered += 1;
                }
            const at = (py * size + px) * 4;
            if (covered === 0) continue;
            pixels[at] = Math.round(red / covered);
            pixels[at + 1] = Math.round(green / covered);
            pixels[at + 2] = Math.round(blue / covered);
            pixels[at + 3] = Math.round((255 * covered) / (samples * samples));
        }
    return pixels;
}

export function iconPng(size) {
    return encodePng(size, size, drawIcon(size));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const out = fileURLToPath(new URL("../src/extension/icons/", import.meta.url));
    mkdirSync(out, { recursive: true });
    for (const size of ICON_SIZES) {
        writeFileSync(join(out, `icon-${size}.png`), iconPng(size));
        console.log(`wrote icon-${size}.png`);
    }
}

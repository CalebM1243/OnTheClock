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
/** The dashboard's home-screen icons (src/dashboard/public/icons): filled edge to edge,
 * because a phone paints transparent corners black and rounds the square itself. */
export const APP_ICON_SIZES = [180, 192, 512];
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

/** The home-screen icon at `size`: the mark at 70% on the panel's dark square. */
export function appIconPng(size) {
    const art = Math.round(size * 0.7);
    const mark = drawIcon(art);
    const pad = Math.floor((size - art) / 2);
    const pixels = Buffer.alloc(size * size * 4);
    for (let at = 0; at < pixels.length; at += 4) pixels.set([...DARK, 255], at);
    for (let y = 0; y < art; y += 1)
        for (let x = 0; x < art; x += 1) {
            const from = (y * art + x) * 4;
            const to = ((y + pad) * size + x + pad) * 4;
            const alpha = mark[from + 3] / 255;
            for (let c = 0; c < 3; c += 1)
                pixels[to + c] = Math.round(mark[from + c] * alpha + DARK[c] * (1 - alpha));
        }
    return encodePng(size, size, pixels);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const out = fileURLToPath(new URL("../src/extension/icons/", import.meta.url));
    mkdirSync(out, { recursive: true });
    for (const size of ICON_SIZES) {
        writeFileSync(join(out, `icon-${size}.png`), iconPng(size));
        console.log(`wrote icon-${size}.png`);
    }
    const app = fileURLToPath(new URL("../src/dashboard/public/icons/", import.meta.url));
    mkdirSync(app, { recursive: true });
    for (const size of APP_ICON_SIZES) {
        writeFileSync(join(app, `icon-${size}.png`), appIconPng(size));
        console.log(`wrote app icon-${size}.png`);
    }
}

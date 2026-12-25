// The product's icon: the Handcuff mark (an H of two posts, amber and cream, joined by
// a football) on the panel's dark rounded tile, drawn at each size Chrome asks for. Drawn
// here in code, not in an image editor, so it is the same on every machine and a test
// can check the checked-in files are what this draws. The coordinates are those of the
// approved logo (logo/handcuff-mark.svg in the project's marketing kit, 96 units square).
//
//     node scripts/icons.mjs          # writes src/extension/icons/icon-<size>.png
//
// The Chrome Web Store wants the 128 px icon's artwork 96 px across with 16 px of
// transparent space around it; the small toolbar sizes fill their square. The football's
// laces are left out at 32 px and below, where they would only be noise.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { encodePng } from "./png.mjs";

export const ICON_SIZES = [16, 32, 48, 128];
/** The dashboard's home-screen icons (src/dashboard/public/icons): filled edge to edge,
 * because a phone paints transparent corners black and rounds the square itself. */
export const APP_ICON_SIZES = [180, 192, 512];
export const AMBER = [0xff, 0xb2, 0x24];
export const CREAM = [0xf6, 0xf1, 0xe6];
/** The tile behind the mark: the app's page color in dark mode (site/tokens.ts). */
export const DARK = [0x1a, 0x12, 0x10];

/** Transparent space around the artwork, in pixels, at each size. */
export function paddingFor(size) {
    return size === 128 ? 16 : size >= 48 ? 2 : 0;
}

function segmentDistance(px, py, ax, ay, bx, by) {
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2));
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** A lens (two quadratic curves meeting at both ends) from x0 to x1 on the line y = 48,
 * bulging `bulge` units up and down at its middle control point. */
function inLens(x, y, x0, x1, bulge) {
    if (x < x0 || x > x1) return false;
    const t = (x - x0) / (x1 - x0);
    return Math.abs(y - 48) <= 2 * bulge * t * (1 - t);
}

/** The colour of the mark at a point of its 96-unit drawing, or null where it is empty. */
function markAt(x, y, laces) {
    if (inLens(x, y, 29.5, 66.5, 22)) {
        if (
            laces &&
            (segmentDistance(x, y, 41, 48, 55, 48) <= 1.3 ||
                segmentDistance(x, y, 44, 44, 44, 52) <= 1.3 ||
                segmentDistance(x, y, 52, 44, 52, 52) <= 1.3)
        )
            return null;
        return AMBER;
    }
    if (inLens(x, y, 24, 72, 27)) return null;
    if (segmentDistance(x, y, 25.5, 24.5, 25.5, 71.5) <= 8.5) return AMBER;
    if (segmentDistance(x, y, 70.5, 24.5, 70.5, 71.5) <= 8.5) return CREAM;
    return null;
}

/** Whether a point of the 96-unit tile is inside its rounded square (corner radius 22). */
function inTile(x, y) {
    const r = 22;
    const cx = Math.min(Math.max(x, r), 96 - r);
    const cy = Math.min(Math.max(y, r), 96 - r);
    return Math.hypot(x - cx, y - cy) <= r;
}

/** The colour at a point of the tile, or null outside the rounded square. The mark is
 * 89% of the tile, centred as in the logo file. */
function colourAt(x, y, laces) {
    if (!inTile(x, y)) return null;
    return markAt((x - 5.3) / 0.89, (y - 5.3) / 0.89, laces) ?? DARK;
}

/** RGBA pixels of the icon at `size`, each pixel the average of 8 x 8 samples. */
export function drawIcon(size) {
    const pad = paddingFor(size);
    const art = size - 2 * pad;
    const scale = 96 / art;
    const laces = size > 32;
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
                    const colour = colourAt(x, y, laces);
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

/** The mark alone (no tile) at `size`, transparent around it. */
function drawMark(size) {
    const samples = 8;
    const laces = size > 32;
    const pixels = Buffer.alloc(size * size * 4);
    for (let py = 0; py < size; py += 1)
        for (let px = 0; px < size; px += 1) {
            let red = 0;
            let green = 0;
            let blue = 0;
            let covered = 0;
            for (let sy = 0; sy < samples; sy += 1)
                for (let sx = 0; sx < samples; sx += 1) {
                    // The logo's viewBox: 72 units from (12, 12).
                    const x = 12 + ((px + (sx + 0.5) / samples) * 72) / size;
                    const y = 12 + ((py + (sy + 0.5) / samples) * 72) / size;
                    const colour = markAt(x, y, laces);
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

/** The home-screen icon at `size`: the mark at 70% on the panel's dark square, edge to
 * edge (a phone rounds the square itself). */
export function appIconPng(size) {
    const art = Math.round(size * 0.7);
    const mark = drawMark(art);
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

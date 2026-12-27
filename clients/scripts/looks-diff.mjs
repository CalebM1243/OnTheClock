/** The counting behind compare-looks.mjs: pure, so it is tested in Node and also run in
 * the browser, where the pictures are (see `differences` there). */

/**
 * Compares two RGBA pictures. A pixel has changed when one of its colors differs by more
 * than `limit` (text drawn at a fraction of a pixel differs a little by chance), or when
 * only one of the pictures reaches it (one page is taller). The mask shows the first
 * picture faded, with the changed pixels red. It stands alone, with no import, because
 * the script hands its source to the page.
 *
 * @param {{ data: Uint8ClampedArray, width: number, height: number }} before
 * @param {{ data: Uint8ClampedArray, width: number, height: number }} after
 * @param {number} limit
 */
export function differences(before, after, limit) {
    const width = Math.max(before.width, after.width);
    const height = Math.max(before.height, after.height);
    const mask = new Uint8ClampedArray(width * height * 4);
    const at = (picture, x, y) =>
        x < picture.width && y < picture.height ? (y * picture.width + x) * 4 : -1;
    let changed = 0;
    for (let y = 0; y < height; y += 1) {
        for (let x = 0; x < width; x += 1) {
            const a = at(before, x, y);
            const b = at(after, x, y);
            let differs = a < 0 || b < 0;
            for (let c = 0; c < 3 && !differs; c += 1)
                differs = Math.abs(before.data[a + c] - after.data[b + c]) > limit;
            const out = (y * width + x) * 4;
            if (differs) {
                changed += 1;
                mask.set([230, 20, 60, 255], out);
            } else {
                for (let c = 0; c < 3; c += 1) mask[out + c] = 190 + before.data[a + c] / 4;
                mask[out + 3] = 255;
            }
        }
    }
    return { changed, total: width * height, width, height, mask };
}

/** The share of changed pixels, in percent. */
export const share = ({ changed, total }) => (total === 0 ? 0 : (100 * changed) / total);

/** The results that changed, the most changed first. */
export const changedFirst = (results) =>
    results.filter((one) => one.changed > 0).sort((a, b) => share(b) - share(a));

/** One line for the terminal: `waivers phone dark 3.2%`. A change too small to show in
 * one decimal is still a change. */
export function line(one) {
    const percent = share(one);
    return `${one.name} ${one.device} ${one.scheme} ${percent < 0.1 ? "<0.1" : percent.toFixed(1)}%`;
}

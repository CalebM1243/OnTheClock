/** A picture that is fetched only when it is near the screen names its address last.
 *
 * Preact sets a new element's attributes in the order they are written. A browser may start
 * fetching the moment `src` is set, and an `<img>` is lazy only from the moment `loading` is:
 * with `src` first, the front page fetched every picture of both looks as the app took over
 * from its drawn first screen (tests/e2e/lazy-pictures.e2e.mjs shows it in a browser). */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(import.meta.dirname, "../src");

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? sources(join(dir, entry.name))
      : entry.name.endsWith(".tsx")
        ? [join(dir, entry.name)]
        : [],
  );
}

/** Each `<img …>` of `code` that is lazy: where it is, and whether `src` comes last of the
 * attributes a browser acts on when fetching. */
export function lazyPictures(code: string): { line: number; srcLast: boolean }[] {
  const found = [];
  for (const tag of code.matchAll(/<img\b.*?\/>/gs)) {
    const text = tag[0];
    if (!/\bloading="lazy"/.test(text)) continue;
    const src = text.search(/\bsrc=/);
    const later = ["loading=", "decoding=", "referrerPolicy=", "onError=", "onLoad="].map((name) =>
      text.indexOf(name),
    );
    found.push({
      line: code.slice(0, tag.index).split("\n").length,
      srcLast: src >= 0 && later.every((at) => at < src),
    });
  }
  return found;
}

describe("a lazy picture", () => {
  it("is told to wait, and who to tell when it fails, before it is given its address", () => {
    const wrong = sources(SRC).flatMap((file) =>
      lazyPictures(readFileSync(file, "utf8"))
        .filter((picture) => !picture.srcLast)
        .map((picture) => `${file.slice(SRC.length + 1)}:${picture.line}`),
    );
    expect(wrong).toEqual([]);
  });

  it("is found in the app at all: the search is not empty", () => {
    const all = sources(SRC).flatMap((file) => lazyPictures(readFileSync(file, "utf8")));
    expect(all.length).toBeGreaterThanOrEqual(5);
  });

  it("is told apart from one with its address first, and from one that never waits", () => {
    const first = '<img\n  src={a}\n  alt=""\n  loading="lazy"\n/>';
    const last = '<img\n  alt=""\n  loading="lazy"\n  onError={f}\n  src={a}\n/>';
    const handlerAfter = '<img loading="lazy" src={a} onError={f} />';
    const eager = '<img src={a} alt="" />';
    expect(lazyPictures(first)).toEqual([{ line: 1, srcLast: false }]);
    expect(lazyPictures(last)).toEqual([{ line: 1, srcLast: true }]);
    expect(lazyPictures(handlerAfter)).toEqual([{ line: 1, srcLast: false }]);
    expect(lazyPictures(eager)).toEqual([]);
    expect(lazyPictures(`<p>\n</p>\n${last}`)).toEqual([{ line: 3, srcLast: true }]);
    // An arrow in a handler does not end the element.
    const arrows = '<img loading="lazy" onLoad={() => set(1)} onError={() => set(2)} src={a} />';
    expect(lazyPictures(arrows)).toEqual([{ line: 1, srcLast: true }]);
    expect(lazyPictures(arrows.replace(" src={a}", "").replace("<img", "<img src={a}"))).toEqual([
      { line: 1, srcLast: false },
    ]);
  });
});

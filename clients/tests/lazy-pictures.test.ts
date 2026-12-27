/** A picture that may wait must be told so before it is told what to load. */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..", "src");

/** The text of every `<img ... />` in the sources that has `loading`. */
function lazyPictures(): { file: string; tag: string }[] {
  return readdirSync(SRC, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".tsx"))
    .flatMap((file) =>
      (readFileSync(join(SRC, file), "utf8").match(/<img\s[\s\S]*?\/>/g) ?? [])
        .filter((tag) => /\sloading=/.test(tag))
        .map((tag) => ({ file, tag })),
    );
}

describe("pictures that wait", () => {
  it("are told to before they are given an address", () => {
    const pictures = lazyPictures();
    expect(pictures.length).toBeGreaterThanOrEqual(6);
    // Preact sets attributes as written: an address set first is fetched at once.
    const early = pictures.filter(({ tag }) => {
      const address = tag.search(/\ssrc(set|Set)?=/);
      return address < tag.search(/\sloading=/);
    });
    expect(early.map(({ file }) => file)).toEqual([]);
  });
});

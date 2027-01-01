/** A button that covers its card must not take a transform when pressed (#3215): it would
 * become its cover's frame, the cover would shrink from under the finger and the tap would
 * miss. So only `.ot-cover` (and the player's `.ot-tap`) may cover, and neither moves. */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "../src");

const files = readdirSync(SRC, { recursive: true, encoding: "utf8" }).filter((file) =>
  /\.(tsx?|css)$/.test(file),
);
const styles = files.map((file) => readFileSync(join(SRC, file), "utf8")).join("\n");

/** What may draw over the whole of its box: links, which no rule shrinks, the two classes
 * the pressed rule leaves alone, and things that are not buttons. */
const MAY_COVER = [
  /(^| )a$/,
  /^\.ot-cover$/,
  /^\.ot-tap$/,
  // Drawings on a bar, a card or a picture: nothing is pressed.
  /^\.oth-list img$/,
  /^\.ola-bar\[data-half="true"\]$/,
  /^\.otl-match$/,
  /^\.otl-chance$/,
  /^\.otv-body\[data-came\] :is\(\.otv-tile, \.otv-chart\)$/,
  // The to-do list's rows are all links; its style file is being rewritten in PR 3202.
  /^\.otd-rows button$/,
];

/** The selectors whose ::before or ::after is laid over the whole box. */
function covers(css: string): string[] {
  const rules = css.matchAll(/(?<=^|[{}])([^{}\n]*::?(?:before|after)[^{}\n]*)\{([^{}]*)\}/gm);
  return [...rules]
    .filter(([, , body]) => /(^|[;{\s])inset: 0\s*(;|$)/.test(body ?? ""))
    .flatMap(([, selectors]) => (selectors ?? "").split(/,(?![^(]*\))/))
    .map((selector) => selector.trim().replace(/::?(before|after)$/, ""));
}

describe("buttons that cover their card", () => {
  it("are seen by this test", () => {
    expect(covers('.a { x: 0 } .b::after { content: ""; inset: 0; }')).toEqual([".b"]);
  });

  it("are all the one class that never moves when pressed", () => {
    const found = covers(styles);
    expect(found).toContain(".ot-cover");
    expect(found.filter((s) => !MAY_COVER.some((ok) => ok.test(s)))).toEqual([]);
  });

  it("are left out of the rule that shrinks a pressed button", () => {
    const shrinks = styles.split("\n").filter((line) => line.includes("transform: scale(0.97)"));
    expect(shrinks).toHaveLength(1);
    expect(shrinks[0]).toContain("button:not(.ot-cover, .ot-tap,");
  });
});

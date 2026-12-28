/** The icon set: every drawing in `site/Icon.tsx` is used somewhere, and a drawing is hidden
 * from screen readers (the words beside it carry the meaning). */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

import { render } from "@testing-library/preact";
import { describe, expect, it } from "vitest";

import { ICON_NAMES, Icon } from "../src/site/Icon";

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    // A League page under More names its icon in its own JSON file.
    return /\.(tsx?|json)$/.test(name) && !path.endsWith("site/Icon.tsx")
      ? [readFileSync(path, "utf8")]
      : [];
  });
}

describe("Icon", () => {
  it("is hidden from screen readers and takes the text color", () => {
    const { container } = render(<Icon name="x" />);
    const svg = container.querySelector("svg");
    expect(svg?.getAttribute("aria-hidden")).toBe("true");
    expect(svg?.getAttribute("stroke")).toBe("currentColor");
    expect(svg?.querySelectorAll("path,circle,rect,line").length).toBeGreaterThan(0);
  });

  it("has no drawing that is used nowhere", () => {
    const all = sources(join(__dirname, "..", "src")).join("\n");
    const unused = ICON_NAMES.filter((name) => !all.includes(`"${name}"`));
    expect(unused).toEqual([]);
  });
});

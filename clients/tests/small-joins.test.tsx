/** Small places where two pages didn't feel like one app (#1511, #1534). */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { FaceName } from "../src/league/TradePicker";
import { Brand, BRAND_CSS } from "../src/site/Brand";
import { PlayerMeta } from "../src/ui/PlayerMeta";

afterEach(cleanup);

describe("Trades, the faces", () => {
  const face = (name: string, position: string) =>
    render(<FaceName player={{ name, position }} />).container.querySelector("strong")!;

  it("calls a defense by its club, and sets a long word a step smaller", () => {
    expect(face("Washington Commanders", "DEF").textContent).toBe("Commanders");
    expect(face("Commanders D/ST", "DEF").textContent).toBe("Commanders");
    expect(face("Washington Commanders", "DEF").hasAttribute("data-long")).toBe(true);
    expect(face("David Montgomery", "RB").hasAttribute("data-long")).toBe(true);
    expect(face("Amon-Ra St. Brown", "WR").hasAttribute("data-long")).toBe(false);
  });

  it("shows Q for questionable, with the whole word read out and no forced new line", () => {
    const { container } = render(
      <PlayerMeta short player={{ position: "RB", injury: "Questionable" }} notes={["120"]} />,
    );
    const tag = container.querySelector(".op-injury")!;
    expect(tag.querySelector("[aria-hidden]")?.textContent).toBe("Q");
    expect(tag.querySelector(".ot-sr")?.textContent).toBe("questionable");
    expect(container.querySelector(".op-turn")).toBeNull();
  });
});

describe("the mark and the name", () => {
  it("are read as the name alone", () => {
    expect(render(<Brand />).container.textContent).toBe("Handcuff");
  });

  it("are drawn together only by the shared piece", () => {
    const src = join(__dirname, "../src");
    const own = (readdirSync(src, { recursive: true }) as string[]).filter(
      (file) =>
        file.endsWith(".tsx") &&
        /<(Logo|Mark)\b[^>]*\/>\s*(<\w+[^>]*>)?\s*Handcuff/.test(
          readFileSync(join(src, file), "utf8"),
        ),
    );
    expect(own.map((file) => file.replaceAll("\\", "/"))).toEqual(["site/Brand.tsx"]);
  });

  it("have the same room on the pages with no script", () => {
    expect(BRAND_CSS).toContain("width: 3.3em;");
    for (const page of ["guide", "privacy", "terms"]) {
      const html = readFileSync(join(__dirname, `../src/dashboard/${page}/index.html`), "utf8");
      expect(html).toMatch(/\.site-name b \{\s*width: 3\.3em;/);
    }
  });
});

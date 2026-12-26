/** The type scale's rule (#1831): a sentence is set in the body size, a label in the small one. */
import { describe, expect, it } from "vitest";

import { LINEUP_CSS } from "../src/league/lineup.styles";
import { LEAGUE_CSS } from "../src/league/styles";
import { TEAM_CSS } from "../src/league/team.styles";
import { WEEK_CSS } from "../src/league/week.styles";
import { SITE_CSS } from "../src/site/base";
import { WIDE_CSS, WIDE_FROM } from "../src/site/wide";

/** The font size set by the last rule that opens with `selector` and sets one, as written. */
function sizeOf(css: string, selector: string): string | undefined {
  const rules = css
    .split("\n")
    .filter((line) => line.trimStart().startsWith(`${selector} {`) && line.includes("font-size:"));
  return /font-size: ([^;]+);/.exec(rules.at(-1) ?? "")?.[1];
}

const BODY = "var(--ot-text-base)";
const SMALL = "var(--ot-text-sm)";

describe("text sizes", () => {
  it.each([
    [LEAGUE_CSS, ".ots-card .otl-note"],
    [LEAGUE_CSS, ".otl-sure"],
    [LEAGUE_CSS, ".ots-card .otl-window"],
    [LEAGUE_CSS, ".ots-frame .otl-go-count"],
    [WEEK_CSS, ".otl-job-by"],
    [WEEK_CSS, ".otl-job-detail"],
    [WEEK_CSS, ".otl-odds-more"],
    [LINEUP_CSS, ".otl-checked li"],
    [LINEUP_CSS, ".otl-seat strong"],
    [TEAM_CSS, ":where(p).otl-team-sub"],
    [SITE_CSS, ".ots-frame .ots-about p"],
    [SITE_CSS, ":where(.ots-frame) :where(details) > :where(p:not([class]))"],
  ])("a sentence is in the body size: %#", (css, selector) => {
    expect(sizeOf(css, selector)).toBe(BODY);
  });

  it.each([
    [LEAGUE_CSS, ".otl-league-meta"],
    [WEEK_CSS, ".otl-mside-under"],
    [WEEK_CSS, ".ots-card .otl-group"],
    [TEAM_CSS, ".otl-team-sub"],
    [SITE_CSS, ":where(.ots-frame) :where(details)"],
    [SITE_CSS, ":where(.ots-frame) :where(label)"],
  ])("a label or a caption stays small: %#", (css, selector) => {
    expect(sizeOf(css, selector)).toBe(SMALL);
  });

  it("keeps a note that is a caption small, after the rule for notes", () => {
    const note = LEAGUE_CSS.indexOf(".ots-card .otl-note {");
    const caption = LEAGUE_CSS.indexOf(".ots-card :where(span).otl-note");
    expect(note).toBeGreaterThan(-1);
    expect(caption).toBeGreaterThan(note);
    expect(LEAGUE_CSS.slice(caption).split("\n")[0]).toContain(SMALL);
  });

  it("sets the top menu and the tabs in the body size on a laptop only", () => {
    const wide = WIDE_CSS.slice(WIDE_CSS.indexOf(`@media ${WIDE_FROM}`));
    const rule = wide.split("\n").find((line) => line.includes(".ot-tabbar.ot-tabbar button"));
    expect(rule).toContain(".ot-sitenav.ot-sitenav");
    expect(rule).toContain(".ots-pages.ots-pages a");
    expect(rule).toContain(`font-size: ${BODY}`);
    expect(sizeOf(SITE_CSS, ".ot-tabbar button")).toBe(SMALL);
  });

  it("never names a size under the smallest step", () => {
    for (const css of [LEAGUE_CSS, WEEK_CSS, LINEUP_CSS, TEAM_CSS])
      expect(css).not.toMatch(/font-size: (?:[0-9]|1[01])(?:\.\d+)?px/);
  });
});

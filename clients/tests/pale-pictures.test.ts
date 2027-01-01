/** A white or pale logo keeps an edge on a light page, and on the cream plate in both looks. */
import { describe, expect, it } from "vitest";

import { TEAM_DISC_CSS } from "../src/site/TeamDisc";
import { COLOR, LIGHT, RESET_CSS } from "../src/site/tokens";
import { PLAYER_PIC_CSS } from "../src/ui/player-pic.styles";

describe("pale pictures", () => {
  it("gives every logo an edge in the light look only", () => {
    expect(RESET_CSS).toContain('img[src*="teamlogos"] { filter: var(--ot-logo-edge); }');
    expect(COLOR.logoEdge).toBe("none");
    expect(LIGHT.color.logoEdge).toContain("drop-shadow");
  });

  it("gives a logo on the cream plate an edge whatever the look", () => {
    expect(PLAYER_PIC_CSS).toMatch(
      /\.op-pic \.op-logo-img, \.op-pic \.op-big-logo \{ filter: drop-shadow/,
    );
  });

  it("rings a picture a manager chose on a light page", () => {
    expect(TEAM_DISC_CSS).toContain("outline: 1px solid var(--ot-picture-edge)");
    expect(COLOR.pictureEdge).toBe("transparent");
    expect(LIGHT.color.pictureEdge).not.toBe("transparent");
  });
});

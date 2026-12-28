/** Look faults found on the pages of 27 December: names with no room, clubs with no logo,
 * and player lines written another way than everywhere else. */
import { describe, expect, it } from "vitest";

import { BOARD_CSS } from "../src/board/styles";
import { OUTLOOK_CSS } from "../src/outlook/styles";
import { RANKINGS_CSS } from "../src/rankings/styles";
import { STREAMERS_CSS } from "../src/streamers/styles";

describe("names get room", () => {
  it("keeps each half of Bargains and Movers to one column of rows", () => {
    expect(BOARD_CSS).toContain(".ots-two .otb-rows { grid-template-columns: minmax(0, 1fr); }");
  });

  it("never breaks the Free and Yours marks inside a rankings name", () => {
    expect(RANKINGS_CSS).toMatch(/\.otrk-mark \{[^}]*white-space: nowrap/);
  });
});

describe("clubs have their logo", () => {
  it("styles it on the weather and defenses pages", () => {
    for (const css of [OUTLOOK_CSS, STREAMERS_CSS]) expect(css).toContain(".ont-logo {");
  });
});

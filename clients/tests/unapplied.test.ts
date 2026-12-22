import { describe, expect, it } from "vitest";
import { unappliedNote } from "../src/core/unapplied";

describe("unappliedNote", () => {
  it("is silent when every rule is counted", () => {
    expect(unappliedNote({})).toBeNull();
    expect(unappliedNote(undefined)).toBeNull();
    expect(unappliedNote({ pts_allow_0: 0, espn_stat_209: 1 })).toBeNull();
  });

  it("names the kinds of rule left out once each, in a fixed order", () => {
    expect(
      unappliedNote({
        bonus_rec_yd_100: 3,
        yds_allow_0_100: 5,
        pts_allow_35p: -3,
        bonus_rush_yd_200: 4,
        rec_td_40p: 2,
        st_td: 6,
      }),
    ).toBe(
      "Not in the projected points: defense points and yards allowed, return, fumble and defense scores, big-game bonuses, long touchdown bonuses.",
    );
  });

  it("counts the rules it has no name for", () => {
    expect(unappliedNote({ espn_stat_199: 1 })).toBe("Not in the projected points: 1 league rule.");
    expect(unappliedNote({ pass_sack: -1, something: 1, else: 2 })).toBe(
      "Not in the projected points: sacks taken, 2 other league rules.",
    );
  });
});

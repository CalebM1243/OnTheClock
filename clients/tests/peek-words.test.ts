import { describe, expect, it } from "vitest";

import type { AllPlay } from "../src/dashboard/front/peek-facts";
import type { PeekDraft } from "../src/dashboard/front/peek-read";
import * as words from "../src/dashboard/front/peek-words";

const allPlay = (luck: number, rank = 2): AllPlay => ({
  wins: 97,
  losses: 57,
  ties: 0,
  rank,
  luck,
});
const draft = (over: Partial<PeekDraft> = {}): PeekDraft => ({
  status: "pre_draft",
  type: "snake",
  startTime: Date.UTC(2027, 7, 28, 23, 0),
  teams: 12,
  rounds: 15,
  slot: 7,
  ...over,
});

describe("the card's words", () => {
  it("writes places the way people say them", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111].map(words.ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "11th",
      "12th",
      "13th",
      "21st",
      "22nd",
      "23rd",
      "101st",
      "111th",
    ]);
  });

  it("writes points with one decimal and a record with ties only when there are some", () => {
    expect(words.points(1916.46)).toBe("1,916.5");
    expect(words.points(7)).toBe("7.0");
    expect(words.record(10, 4, 0)).toBe("10-4");
    expect(words.record(2, 2, 1)).toBe("2-2-1");
  });

  it("titles the card by where the league is in its year", () => {
    expect(words.cardTitle("in_season", "2026", true)).toBe("Your season so far");
    expect(words.cardTitle("post_season", "2026", true)).toBe("Your regular season");
    expect(words.cardTitle("complete", "2026", true)).toBe("Your 2026 season");
    expect(words.cardTitle("in_season", "2025", false)).toBe("Your 2025 season");
    expect(words.cardTitle("pre_draft", "2027", true)).toBe("Your draft");
    expect(words.cardTitle("drafting", "2027", true)).toBe("Your draft");
  });

  it("says a schedule helped or hurt only from about one win", () => {
    expect(words.luckLine(allPlay(-1.44))).toBe("Your schedule cost you about 1.4 wins.");
    expect(words.luckLine(allPlay(2.26))).toBe("Your schedule gave you about 2.3 wins.");
    expect(words.luckLine(allPlay(-0.97))).toBe("Your schedule cost you about 1 win.");
    expect(words.luckLine(allPlay(0.94))).toBe("Your record is about what your scoring earned.");
    expect(words.luckLine(allPlay(0))).toBe("Your record is about what your scoring earned.");
  });

  it("ranks the all-play record and the points", () => {
    expect(words.allPlayLine(allPlay(0, 1))).toBe(
      "Against every team, every week: 97-57, the best in the league.",
    );
    expect(words.allPlayLine(allPlay(0, 3))).toContain("3rd best in the league");
  });

  it("counts top scores in plain words", () => {
    const best = { week: 7, points: 185.7, against: 100, result: "won" as const, top: true };
    expect(words.bestLine(best, 0)).toBe("Best week: week 7, 185.7 points.");
    expect(words.bestLine(best, 1)).toContain("top score once.");
    expect(words.bestLine(best, 2)).toContain("top score twice.");
    expect(words.bestLine(best, 3)).toContain("top score 3 times.");
  });

  it("describes a draft: when, what kind, and the visitor's pick", () => {
    expect(words.draftWhen(draft(), "en-US")).toMatch(/Aug 28/);
    expect(words.draftWhen(draft({ startTime: null }))).toBe("No date yet");
    expect(words.draftWhen(draft({ status: "drafting" }))).toBe("Drafting now");
    expect(words.draftDetails(draft())).toBe("Snake draft, 15 rounds, 12 teams.");
    expect(words.draftDetails(draft({ type: "odd", rounds: null, teams: 0 }))).toBe("Draft.");
    expect(words.draftSlot(draft())).toBe("You pick 7th.");
    expect(words.draftSlot(draft({ slot: null }))).toBe("The pick order isn't set yet.");
    expect(words.draftSlot(draft({ type: "auction" }))).toBe(
      "Everyone bids, so there is no pick order.",
    );
  });

  it("never says what Handcuff would have won or scored", () => {
    const said = [
      words.bridge("in_season", true),
      words.bridge("post_season", true),
      words.bridge("complete", true),
      words.bridge("in_season", false),
      words.bridge("pre_draft", true),
      words.PEEK_PROMISE,
    ].join(" ");
    expect(said).not.toMatch(/would have|more points|win more|beat|guarantee|proven/i);
  });

  it("writes schedule luck as a signed number, and nothing for about none", () => {
    expect(words.luckNumber(1.84)).toBe("+1.8");
    expect(words.luckNumber(-2.44)).toBe("−2.4");
    expect(words.luckNumber(0.04)).toBe("0.0");
    expect(words.luckNumber(-0.04)).toBe("0.0");
    expect(words.luckRowLabel("My Team", 1.84)).toBe(
      "My Team: the schedule gave about 1.8 wins. Show this team.",
    );
    expect(words.luckRowLabel("My Team", -2.44)).toBe(
      "My Team: the schedule cost about 2.4 wins. Show this team.",
    );
    expect(words.luckRowLabel("My Team", 0)).toMatch(/about what its scoring earned/);
    expect(words.shareText("Test League")).toBe(
      "Test League: who the schedule helped, and who it hurt.",
    );
  });
});

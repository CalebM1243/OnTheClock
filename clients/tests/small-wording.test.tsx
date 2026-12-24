import { describe, expect, it } from "vitest";

import type { WaiverAdvice } from "../src/core/api.gen";
import { draftHeading } from "../src/league/DraftGate";
import { readState } from "../src/league/draft-state";
import { bare, stopped } from "../src/league/names";
import { buildAwards } from "../src/league/recap";
import { pickupJobs } from "../src/league/this-week";

describe("small wording (#1321)", () => {
  it("adds one full stop after Jr. and Sr.", () => {
    expect(stopped("Drop Marvin Mims Jr.")).toBe("Drop Marvin Mims Jr.");
    expect(stopped("Drop Bo")).toBe("Drop Bo.");
    expect(bare("Drop Marvin Mims Jr.")).toBe("Drop Marvin Mims Jr.");
    expect(bare("Drop Bo.")).toBe("Drop Bo");
  });

  const player = (name: string) => ({ playerId: name, name, position: "WR", team: "X" });

  it("does so in a pickup", () => {
    const move = {
      add: player("Ann"),
      drop: player("Marvin Mims Jr."),
      toIr: null,
      bid: null,
      gain: 2,
      weeksLeft: null,
      fromNextWeek: false,
      addable: "now",
    };
    const advice = { moves: [move], streams: [] } as unknown as WaiverAdvice;
    expect(pickupJobs(advice, null).pickups[0]?.text).toBe("Add Ann, drop Marvin Mims Jr.");
  });

  it("does so in a defense swap", () => {
    const stream = {
      add: player("Bears"),
      drop: player("Lions Sr."),
      needsDrop: true,
      bid: null,
      addPoints: 8,
      addable: "now",
    };
    const advice = { moves: [], streams: [stream], linesAt: "x" } as unknown as WaiverAdvice;
    expect(pickupJobs(advice, null).pickups[0]?.text).toBe("Add Bears, drop Lions Sr.");
  });

  it("does so in the recap", () => {
    const awards = buildAwards({
      transactions: {
        moves: [
          {
            kind: "waiver",
            week: 3,
            winner: 1,
            swing: 9,
            sides: [{ team: 1, gain: 9, gets: ["Marvin Mims Jr."], gives: [] }],
          },
        ],
        teams: [],
      } as unknown as NonNullable<Parameters<typeof buildAwards>[0]["transactions"]>,
    });
    expect(awards.find((a) => a.id === "best-pickup")?.detail).toBe(
      "Week 3: picked up Marvin Mims Jr.",
    );
  });

  it("names the day of the draft, or says it was planned", () => {
    const at = new Date(2027, 7, 28, 19, 0).getTime();
    expect(draftHeading(at, false, at - 1)).toMatch(/^Your draft is Sat, Aug 28, 7:00/);
    expect(draftHeading(at, false, at + 1)).toMatch(/^Your draft was planned for Sat, Aug 28/);
    expect(draftHeading(null, false, at)).toBe("Your draft hasn't happened yet");
    expect(draftHeading(null, true, at)).toBe("Your draft hadn't happened when ESPN was last read");
  });

  it("reads Sleeper's date from the league answer", () => {
    const read = readState({ status: "pre_draft", draftId: "1", draftDate: 1_800_000_000_000 });
    expect(read?.state).toMatchObject({ kind: "pre-draft", startsAt: 1_800_000_000_000 });
  });
});

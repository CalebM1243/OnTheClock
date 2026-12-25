/** Two picks in a row (#1571): the chance to last is about the pick after both, and the card
 * says so. */
import { describe, expect, it } from "vitest";

import { buildView } from "../src/core/view";
import { reduce, type DraftState } from "../src/core/state";
import { demoMessages } from "../src/demo/scenario";
import { NOW, demo, demoState } from "./helpers";

/** On the clock at pick 31 with advice for it; `change` edits that advice. */
function onTheClock(change: (advice: any) => void): DraftState {
  const messages = demoMessages(demo({ picksMade: 30 }));
  const said = (type: string) => structuredClone(messages.find((m) => m.type === type)!) as any;
  const advice = said("advice");
  change(advice.advice);
  return [said("live"), advice].reduce(
    (state, message) => reduce(state, { kind: "message", message, heardAt: NOW }),
    demoState({ picksMade: 30 }),
  );
}

function shown(change: (advice: any) => void) {
  const advice = buildView(onTheClock(change), 7, NOW).advice;
  return [advice.oddsLabel, advice.best!.reasons[0]!] as const;
}

/** The first option's chance, with others less likely to last than it may need. */
const chance = (advice: any, stays: number) => {
  advice.advice.options.forEach((option: any) => (option.stays = stays));
};

describe("which pick the chance is about", () => {
  it("is the following pick in an ordinary turn", () => {
    const [heading, reason] = shown((advice) => {
      chance(advice, 0.07);
      advice.pickNo = 31;
      advice.followingPickNo = advice.waitingPickNo = 42;
    });
    expect(heading).toBe("There at 4.06");
    expect(reason).toBe("Only 7% to still be there at your next pick (4.06).");
  });

  it.each([
    [0.004, "Only <1% to still be there at your next pick (4.06), after your two picks."],
    [0.07, "Only 7% to still be there at your next pick (4.06), after your two picks."],
    [
      0.56,
      "56% to still be there at your next pick (4.06), after your two picks: about a coin flip.",
    ],
    [
      0.8,
      "80% to still be there at your next pick (4.06), after your two picks, but still the best value now.",
    ],
    [
      0.99,
      "99% to still be there at your next pick (4.06), after your two picks. Nothing better is at risk before then, so the order barely matters.",
    ],
  ])("is the pick after the pair at %s", (stays, words) => {
    const [heading, reason] = shown((advice) => {
      chance(advice, stays);
      advice.pickNo = 31;
      advice.followingPickNo = 32;
      advice.waitingPickNo = 42;
    });
    expect(heading).toBe("There at 4.06");
    expect(reason).toBe(words);
  });

  it("is not named by an older server at the first of two picks", () => {
    const [heading, reason] = shown((advice) => {
      chance(advice, 0.07);
      advice.pickNo = 31;
      advice.followingPickNo = 32;
      delete advice.waitingPickNo;
    });
    expect(heading).toBe("There next turn");
    expect(reason).toBe("Only 7% to still be there at your next turn.");
  });

  it("is the following pick from an older server otherwise", () => {
    const [heading] = shown((advice) => {
      chance(advice, 0.07);
      advice.pickNo = 31;
      advice.followingPickNo = 42;
      delete advice.waitingPickNo;
    });
    expect(heading).toBe("There at 4.06");
  });
});

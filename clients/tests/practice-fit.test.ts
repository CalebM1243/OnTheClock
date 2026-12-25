/** "Your league" brought inside what the practice route takes, kept in step with the server. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { cleanSetup, DEFAULT_SETUP } from "../src/site/league-setup";
import { fitNotes, LIMITS, settingsFromSetup } from "../src/practice/fit";

// The tests run from clients/, next to backend/.
const server = readFileSync(resolve("../backend/src/ontheclock/practice/league.py"), "utf8");
const constant = (name: string): number =>
  Number(new RegExp(`^${name} = (\\d+)`, "m").exec(server)?.[1]);

describe("the practice settings Your league gives", () => {
  it("keep to the limits in the server's PracticeSettings", () => {
    expect(LIMITS.bench).toBe(constant("MAX_BENCH"));
    expect(LIMITS.budget).toEqual([constant("MIN_BUDGET"), constant("MAX_BUDGET")]);
    expect(/flex: int = Field\(default=1, ge=0, le=(\d+)\)/.exec(server)?.[1]).toBe(
      String(LIMITS.flex),
    );
    expect(LIMITS.rounds).toBe(constant("MAX_ROUNDS"));
    const tep = /te_premium: float = Field\(default=0.0, ge=0.0, le=([\d.]+)\)/.exec(server)?.[1];
    expect(Number(tep)).toBe(LIMITS.tePremium);
  });

  it("bring the most Your league allows inside those limits, and say so", () => {
    const wide = cleanSetup({
      teams: 16,
      tePremium: 2,
      auction: true,
      budget: 1,
      slots: { QB: 1, RB: 3, WR: 2, TE: 1, FLEX: 6, BN: 30, DEF: 1 },
    });
    const sent = settingsFromSetup(wide);
    expect(sent.bench).toBe(LIMITS.bench);
    expect(sent.slots?.BN).toBe(LIMITS.bench);
    expect(sent.slots?.FLEX).toBe(6);
    expect(sent.budget).toBe(LIMITS.budget[0]);
    expect(fitNotes(wide)).toEqual(["20 bench spots (yours has 30)", "a $50 budget"]);
    const top = settingsFromSetup({ ...wide, budget: 1000 });
    expect(top.budget).toBe(1000);
    expect(fitNotes({ ...wide, budget: 5000 })).toContain("a $1000 budget");
    expect(settingsFromSetup({ ...wide, budget: 5000 }).budget).toBe(1000);
  });

  it("cut the bench so starters and bench fit what the server takes", () => {
    const deep = cleanSetup({ slots: { QB: 2, RB: 6, WR: 8, TE: 2, FLEX: 2, BN: 30 } });
    const sent = settingsFromSetup(deep);
    const total = Object.values(sent.slots ?? {}).reduce((n, c) => n + c, 0);
    expect(total).toBeLessThanOrEqual(LIMITS.rounds);
    expect(sent.slots?.BN).toBe(16);
    expect(fitNotes(deep)).toEqual(["16 bench spots (yours has 30)"]);
  });

  it("send the league's own lineup and passing touchdown value", () => {
    const three = cleanSetup({
      passTd: 6,
      slots: { QB: 1, RB: 2, WR: 3, TE: 1, DEF: 1, BN: 6 },
    });
    expect(settingsFromSetup(three)).toMatchObject({
      passTd: 6,
      slots: { QB: 1, RB: 2, WR: 3, TE: 1, DEF: 1, BN: 6 },
    });
    expect(fitNotes(three)).toEqual([]);
  });

  it("send the usual budget for a snake draft, whatever an old auction left", () => {
    const snake = { ...DEFAULT_SETUP, auction: false, budget: 1 };
    expect(settingsFromSetup(snake).budget).toBe(200);
    expect(fitNotes(snake)).not.toContain("a $50 budget");
  });
});

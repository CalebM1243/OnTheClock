/** What became of your own claims, on This week (issue #1715). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ClaimResultOut, WaiverAdvice } from "../src/core/api.gen";
import { ClaimsLine, claimsLine, claimText } from "../src/league/ClaimsLine";
import type { LastWeek } from "../src/league/last-week";
import { ThisWeekView } from "../src/league/ThisWeek";
// @ts-expect-error the browser check's made-up answers are plain JavaScript
import { waiverAdvice } from "./e2e/league-fixture.mjs";

const WEDNESDAY = Date.parse("2026-12-16T13:00:00Z");
const UNTIL = "2026-12-17T20:00:00Z";

const player = (name: string, position = "WR", team = "NYG") => ({
  playerId: name,
  name,
  position,
  team,
});
const WON: ClaimResultOut = {
  player: player("Wan'Dale Robinson"),
  won: true,
  bid: 11,
  dropped: player("Rome Odunze", "WR", "CHI"),
  winner: null,
  winnerBid: null,
};
const LOST: ClaimResultOut = {
  player: player("Kansas City Chiefs", "DEF", "KC"),
  won: false,
  bid: 5,
  dropped: null,
  winner: "Team 7",
  winnerBid: 14,
};
const NO_BIDS = { ...LOST, bid: null, winnerBid: null };

afterEach(cleanup);

describe("the words", () => {
  it.each([
    [[WON], "Claims: you got Wan'Dale Robinson."],
    [[LOST], "Claims: you didn't get Kansas City Chiefs."],
    [[WON, LOST], "Claims: you got 1 of 2."],
    [[WON, WON], "Claims: you got 2 of 2."],
    [[LOST, LOST, LOST], "Claims: you got none of 3."],
  ])("in one line (%#)", (claims, line) => {
    expect(claimsLine(claims)).toBe(line);
  });

  it.each([
    [WON, "Wan'Dale Robinson, $11"],
    [{ ...WON, bid: 0 }, "Wan'Dale Robinson, $0"],
    [{ ...WON, bid: null }, "Wan'Dale Robinson"],
    [LOST, "Kansas City Chiefs went to Team 7 for $14 (you bid $5)"],
    [NO_BIDS, "Kansas City Chiefs went to Team 7"],
  ])("for each claim (%#)", (claim, text) => {
    expect(claimText(claim)).toBe(text);
  });
});

describe("on This week", () => {
  const results = { ranAt: "2026-12-16T08:00:00Z", until: UNTIL, claims: [WON, LOST] };
  const last: LastWeek = { short: "", long: "Week 14: you won", until: Date.parse(UNTIL) };

  function show(claims: WaiverAdvice["claims"], now = WEDNESDAY) {
    const answer = {
      ...waiverAdvice(),
      alerts: [],
      ...(claims && { claims }),
    } as unknown as WaiverAdvice;
    return render(
      <ThisWeekView
        lineup={{ kind: "problem", message: "no" }}
        advice={{ kind: "ok", advice: answer }}
        platform="sleeper"
        last={last}
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={now}
      />,
    );
  }

  it("stands closed under last week's result and opens to a row a claim", () => {
    const { container } = show(results);
    const fold = container.querySelector("details.otl-claims");
    expect(fold?.previousElementSibling?.textContent).toContain("Week 14: you won");
    expect((fold as HTMLDetailsElement).open).toBe(false);
    screen.getByText("Claims: you got 1 of 2.");
    const rows = [...(fold?.querySelectorAll("li") ?? [])].map((row) => row.textContent);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toContain("Dropped Rome Odunze");
    expect(rows[1]).toContain("went to Team 7 for $14 (you bid $5)");
  });

  it("is gone once it is no longer news, and absent from an answer without it", () => {
    show(results, Date.parse(UNTIL));
    expect(screen.queryByText(/^Claims:/)).toBeNull();
    cleanup();
    show(undefined);
    expect(screen.queryByText(/^Claims:/)).toBeNull();
    cleanup();
    render(<ClaimsLine results={null} now={WEDNESDAY} />);
    expect(screen.queryByText(/^Claims:/)).toBeNull();
  });
});

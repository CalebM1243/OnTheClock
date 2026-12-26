import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { MatchupCard } from "../src/league/MatchupCard";
import { teamFill, teamLetters } from "../src/site/TeamDisc";
// @ts-expect-error the browser check's made-up answers are plain JavaScript
import { lineupAdvice } from "./e2e/league-fixture.mjs";

afterEach(cleanup);

describe("the matchup card's discs", () => {
  it("wear each team's letters and color, as on the other League pages", () => {
    const lineup = lineupAdvice() as unknown as LineupOut;
    const { container } = render(<MatchupCard lineup={lineup} changes={0} />);
    const [mine, theirs] = [...container.querySelectorAll<HTMLElement>(".otl-crest")];
    expect(mine?.getAttribute("data-letters")).toBe(teamLetters(lineup.team));
    expect(mine?.getAttribute("style")).toContain(teamFill(1));
    expect(theirs?.getAttribute("style")).toContain(teamFill(2));
  });

  it("keeps the team's number on your own circle while the name reads You", () => {
    const lineup = { ...(lineupAdvice() as unknown as LineupOut), team: "Team 10" };
    const { container } = render(<MatchupCard lineup={lineup} changes={0} />);
    expect(container.querySelector(".otl-crest")?.getAttribute("data-letters")).toBe("10");
    expect(container.querySelector(".otl-mside-name")?.textContent).toBe("You");
  });
});

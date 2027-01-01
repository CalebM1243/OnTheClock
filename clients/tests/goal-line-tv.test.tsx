/** The mark beside a team on the TV (#2874). Every player is made up. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TeamScoreOut } from "../src/core/api.gen";
import { GameCard } from "../src/sunday/Card";

afterEach(cleanup);

const team = (id: string, redZone?: boolean): TeamScoreOut => ({
  teamId: id,
  name: `Team ${id}`,
  points: 50,
  left: 3,
  projected: null,
  chance: null,
  ...(redZone === undefined
    ? {}
    : {
        near: {
          name: "Bo Jessup",
          position: "RB",
          drive: { redZone, asOf: new Date().toISOString() },
        },
      }),
});

describe("Sunday on the TV", () => {
  it("names the team's player near the goal line in place of who is left", () => {
    render(<GameCard card={[team("1", true), team("2")]} />);
    expect(screen.getByText(/near the goal line/).parentElement?.textContent).toBe(
      "B. Jessup, goal linenear the goal line",
    );
    expect(screen.getAllByText(/3 left/)).toHaveLength(1);
  });

  it("says who is left once he is not", () => {
    render(<GameCard card={[team("1", false), team("2")]} />);
    expect(screen.queryByText(/goal line/)).toBeNull();
    expect(screen.getAllByText(/3 left/)).toHaveLength(2);
  });
});

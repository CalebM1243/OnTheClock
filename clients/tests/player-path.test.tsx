// @vitest-environment happy-dom
/** "In your league" in the player view (issue #2308): the sentences, and the server asked
 * only when the fold is opened. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PathStay, PathStep, PlayerPathOut } from "../src/core/api.gen";
import { InLeague, stayWords, stepWords } from "../src/player/Path";

afterEach(cleanup);

const step = (kind: PathStep["kind"], more: Partial<PathStep> = {}): PathStep => ({
  kind,
  week: 5,
  team: 2,
  other: null,
  round: null,
  pick: null,
  price: null,
  ...more,
});
const stay: PathStay = { team: 1, first: 10, last: 16, started: 6, points: 71.4, bench: 18.2 };
const named = (team: number): string => (team === 1 ? "you" : `Team ${team}`);

describe("the sentences", () => {
  it("says each move", () => {
    expect(stepWords(step("drafted", { week: 0, round: 3, pick: 28 }), named)).toBe(
      "Drafted by Team 2 in round 3 (pick 28).",
    );
    expect(stepWords(step("kept", { price: 40 }), named)).toBe("Kept by Team 2 for $40.");
    expect(stepWords(step("claimed", { team: 1, price: 12, week: 10 }), named)).toBe(
      "Picked up by you for $12, week 10.",
    );
    expect(stepWords(step("traded", { other: 3 }), named)).toBe(
      "Traded from Team 3 to Team 2, week 5.",
    );
    expect(stepWords(step("dropped"), named)).toBe("Dropped by Team 2, week 5.");
    expect(stepWords(step("joined"), named)).toBe("Joined Team 2, week 5.");
  });

  it("says what he did for a team", () => {
    expect(stayWords(stay, named, 1)).toBe(
      "Yours, weeks 10 to 16: started 6, 71.4 points; 18.2 on your bench.",
    );
    expect(stayWords({ ...stay, team: 2, last: 10 }, named, 1)).toBe(
      "Team 2, week 10: started 6, 71.4 points; 18.2 on the bench.",
    );
  });
});

const store = { getItem: () => null };

function fold(answer: unknown, status = 200) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(answer) });
  };
  render(
    <InLeague
      place={{ serverUrl: "https://x.test", storage: store, fetch, token: "k", platform: "espn" }}
      leagueId="77"
      playerId="9"
    />,
  );
  return asked;
}

const open = (): void => {
  const details = screen.getByText("In your league").closest("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
};

describe("the fold", () => {
  const path: PlayerPathOut = {
    steps: [step("drafted", { week: 0, team: 1, round: 1, pick: 2 })],
    stays: [stay],
    teamNames: { "1": "Tackle Box" },
    mine: null,
  };

  it("asks only once it is opened, then tells his way", async () => {
    const asked = fold(path);
    expect(asked).toHaveLength(0);
    open();
    await screen.findByText("Drafted by Tackle Box in round 1 (pick 2).");
    expect(asked).toEqual(["https://x.test/api/v1/espn/leagues/77/players/9/path"]);
  });

  it("says when he was never on a team, and when there is no history yet", async () => {
    fold({ ...path, steps: [], stays: [] });
    open();
    await screen.findByText("He hasn't been on a team in this league this season.");
    cleanup();
    fold({ detail: "no history" }, 404);
    open();
    await screen.findByText("His moves show once your league's history has been read.");
  });
});

import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { AveragePickLine, pickSentence, PickSource } from "../src/board/AveragePickLine";
import type { BoardFetch } from "../src/board/load";
import type { AveragePicks, DayPlace } from "../src/core/api.gen";

afterEach(cleanup);

const day = (date: string, place: number): DayPlace => ({ day: date, place });
const RISING = [
  day("2027-08-03", 41),
  day("2027-08-04", 38),
  day("2027-08-07", 25),
  day("2027-08-08", 30),
  day("2027-08-10", 28),
];

function shown(answer: AveragePicks, status = 200) {
  const asked: string[] = [];
  const fetch: BoardFetch = (url) => {
    asked.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(answer) });
  };
  const view = render(
    <PickSource.Provider value={{ fetch, serverUrl: "https://s.example", token: "k" }}>
      <AveragePickLine playerId="sleeper:1" list="adp_ppr" teams={12} />
    </PickSource.Provider>,
  );
  return { asked, view };
}

describe("the average pick's sentence", () => {
  it("says how far and which way", () => {
    expect(pickSentence(RISING)).toBe("Going 13 picks earlier than on Aug 3.");
    expect(pickSentence([day("2027-08-03", 4), day("2027-08-09", 5)])).toBe(
      "Going 1 pick later than on Aug 3.",
    );
    expect(pickSentence([day("2027-08-03", 4), day("2027-08-09", 4.3)])).toBe(
      "Going about where he was on Aug 3.",
    );
  });

  it("says he hasn't moved after thirty flat days", () => {
    const flat = [day("2027-07-01", 9), day("2027-07-20", 9.2), day("2027-08-10", 9)];
    expect(pickSentence(flat)).toBe("Hasn't moved in 30 days.");
  });
});

describe("the average pick in the player view", () => {
  it("draws the line, naming the first, best and last day, early at the top", async () => {
    const { asked, view } = shown({ since: "2027-08-01", days: RISING });
    await waitFor(() => screen.getByRole("img"));
    expect(asked[0]).toContain("/api/v1/board/players/sleeper%3A1/average-picks?list=adp_ppr");
    expect(view.container.textContent).toContain("Not in the first 400 before Aug 3.");
    expect(view.container.textContent).toContain("Aug 3: 4.05");
    expect(view.container.textContent).toContain("Best Aug 7: 3.01");
    expect(view.container.textContent).toContain("Aug 10: 3.04");
    const ys = view.container
      .querySelector("polyline")!
      .getAttribute("points")!
      .split(" ")
      .map((p) => Number(p.split(",")[1]));
    expect(Math.min(...ys)).toBe(ys[2]);
  });

  it.each([
    ["four days", { since: "2027-08-03", days: RISING.slice(0, 4) }, 200],
    ["a failed read", { since: null, days: [] }, 503],
  ])("shows nothing with %s", async (_, answer, status) => {
    const { asked, view } = shown(answer, status);
    await waitFor(() => expect(asked).toHaveLength(1));
    await new Promise((done) => setTimeout(done, 0));
    expect(view.container.querySelector("section")).toBeNull();
  });
});

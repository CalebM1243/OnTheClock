// @vitest-environment happy-dom
/** How long he is out (issue #2230): the sentences, the curve, the choices and a hurt
 * player filling them in. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Group, TimeOut } from "../src/core/api.gen";
import { timeOutPath } from "../src/timeout/load";
import { TimeOutApp } from "../src/timeout/TimeOutApp";
import { again, headline, weeksFor } from "../src/timeout/words";

afterEach(cleanup);

const back = [0.3, 0.55, 0.7, 0.75, 0.82, 0.85, 0.86, 0.87, 0.88, 0.89, 0.9, 0.9];
const group: Group = { cases: 412, back: [...back], again: 0.31 };

describe("the sentences", () => {
  it("says when half and 8 in 10 were back", () => {
    expect(headline(group, "players")).toBe(
      "Of 412 players who missed a game with it, half were back within 2 weeks and 8 in 10 within 5 weeks.",
    );
    expect(again(group)).toBe("3 in 10 who came back missed another game hurt within four weeks.");
  });

  it("says so when they weren't, or are too few", () => {
    const slow = { cases: 50, back: [0.1, 0.2], again: null };
    expect(headline(slow, "players")).toContain("fewer than half were back within 2 weeks");
    expect(headline({ cases: 12, back: null, again: null }, "tight ends")).toBe(
      "Only 12 tight ends missed a game with it: too few to say how long.",
    );
    expect(weeksFor([0.5], 0.5)).toBe(1);
    expect(again({ cases: 1, back: null, again: null })).toBeNull();
  });
});

const answer: TimeOut = {
  first: 2013,
  last: 2025,
  parts: [
    { part: "hamstring", label: "Hamstring" },
    { part: "knee", label: "Knee" },
  ],
  part: "hamstring",
  position: "ALL",
  everyone: group,
  offReserve: group,
  onReserve: { cases: 9, back: null, again: null },
  hurt: [
    {
      playerId: "p1",
      name: "Test Back",
      position: "RB",
      team: "KC",
      injury: "Out",
      part: "knee",
    },
  ],
};

const store = () => ({
  getItem: (k: string) => (k === "ontheclock.dashboard.v1" ? '{"token":"key"}' : null),
  setItem: () => undefined,
  removeItem: () => undefined,
});

describe("the page", () => {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    const choice = new URL(url).searchParams;
    const body = { ...answer, part: choice.get("part"), position: choice.get("position") };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };

  it("draws the curve as a table, and a hurt player fills the choices in", async () => {
    render(<TimeOutApp serverUrl="https://x.test" storage={store()} fetch={fetch} />);
    await screen.findByText("Hamstring: everyone");
    expect(screen.getAllByRole("table")).toHaveLength(2);
    expect(screen.getAllByRole("table")[0]?.textContent).toContain("55%");
    fireEvent.change(screen.getByLabelText("Or a hurt player"), { target: { value: "p1" } });
    await waitFor(() => expect(asked.at(-1)).toContain("part=knee&position=RB"));
    await screen.findByText("Knee: everyone");
    expect(screen.getByText(/not medical advice/i)).toBeTruthy();
  });

  it("builds the address", () => {
    expect(timeOutPath({ part: "knee", position: "WR" })).toBe(
      "/api/v1/time-out?part=knee&position=WR",
    );
  });
});

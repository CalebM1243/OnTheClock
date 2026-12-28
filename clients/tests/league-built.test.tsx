/** "How teams were built" (issue #2206), on a made-up league. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BuiltOut, BuiltViewOut } from "../src/core/api.gen";
import { BuiltView } from "../src/league/Built";
import { loadBuilt } from "../src/league/built-load";
import { finding, mixWords, shares } from "../src/league/built-words";

afterEach(cleanup);

const view = (drafted: number, added: number, traded = 0): BuiltViewOut => ({
  points: { drafted, added, ...(traded > 0 ? { traded } : {}) },
  best: { drafted: [{ playerId: "1", name: "Ray Alpha", position: "RB", team: "KC", points: 90 }] },
  byWeek: [{ week: 1, points: { drafted, added } }],
});

const LEAGUE: BuiltOut = {
  teams: [
    { team: 1, all: view(580, 310, 110), skill: view(580, 200, 110) },
    { team: 2, all: view(700, 400), skill: view(700, 100) },
  ],
  weeks: [1, 2],
  missingWeeks: [],
  myTeam: 1,
  teamNames: { "1": "Mud Hens", "2": "Night Owls" },
};

describe("how teams were built", () => {
  it("shares add to 100 after rounding", () => {
    const thirds = shares({ drafted: 1, added: 1, traded: 1 });
    expect(thirds.map((s) => s.percent)).toEqual([34, 33, 33]);
    expect(shares({})).toEqual([]);
    expect(mixWords(shares(view(580, 310, 110).points))).toBe(
      "Drafted 58%, picked up 31%, traded for 11%",
    );
  });

  it("finds what you lead the league in, leaving out kickers and defenses", () => {
    // With kickers, team 2 picked up the most; without them, you did.
    expect(finding(LEAGUE)).toBe(
      "Without kickers and defenses, your pickups gave more than anyone's: 200 points.",
    );
    expect(finding({ ...LEAGUE, myTeam: null })).toBe(
      "Without kickers and defenses, Mud Hens's pickups gave more than anyone's: 200 points.",
    );
  });

  it("shows every team, sortable, with your weeks and players", () => {
    const { container } = render(<BuiltView built={LEAGUE} />);
    const names = () => [...container.querySelectorAll(".otlb-teams .otlb-name")];
    expect(names()[0]?.textContent).toBe("Night Owls: 700 points");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "traded" } });
    expect(names()[0]?.textContent).toBe("Mud Hens (you): 110 points");
    expect(screen.getByText("Your weeks")).toBeTruthy();
    expect(screen.getByText("Ray Alpha")).toBeTruthy();
  });

  it("leaves out kickers and defenses when asked", () => {
    const { container } = render(<BuiltView built={LEAGUE} />);
    const mix = () => container.querySelector(".otlb-big .otlb-mix")?.textContent;
    expect(mix()).toBe("Drafted 58%, picked up 31%, traded for 11%");
    fireEvent.click(screen.getByRole("checkbox"));
    expect(mix()).toBe("Drafted 65%, picked up 23%, traded for 12%");
  });

  it("asks for the league, and reads its answers", async () => {
    const asked: string[] = [];
    const answer = (body: unknown, status = 200) =>
      loadBuilt(
        (url) => {
          asked.push(url);
          return Promise.resolve(new Response(JSON.stringify(body), { status }));
        },
        "https://otc.test",
        "key",
        "espn",
        "555",
      );
    expect((await answer(LEAGUE)).kind).toBe("ok");
    expect(asked[0]).toBe("https://otc.test/api/v1/espn/leagues/555/built");
    expect((await answer({})).kind).toBe("problem");
    expect((await answer({ detail: "no week has been played yet" }, 409)).kind).toBe("stale");
  });
});

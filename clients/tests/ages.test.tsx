// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { AgesApp, rowsOf } from "../src/ages/AgesApp";
import type { AgeBar, AgedSeason, Ages } from "../src/core/api.gen";

afterEach(cleanup);

const bar = (age: number, over: Partial<AgeBar> = {}): AgeBar => ({
  age,
  top12: 2,
  top24: 4,
  again: 2,
  of: 4,
  ...over,
});

const aged = (name: string, rank: number): AgedSeason => ({
  playerId: `00-000000${rank % 10}`,
  name,
  team: "KC",
  year: 2020,
  age: 25,
  rank,
  again: true,
});

const ANSWER: Ages = {
  season: 2027,
  first: 1999,
  last: 2025,
  withoutBirthDate: 0,
  positions: ["QB", "RB"].map((position) => ({
    position,
    bars: [bar(25, { of: 20, again: 11 }), bar(26), bar(27, { top12: 0, top24: 1, of: 0 })],
    oldest: [aged(`Old ${position}`, 3)],
    youngest: [],
  })),
};

const kept: Record<string, string> = {};
const storage = {
  getItem: (key: string) => kept[key] ?? null,
  setItem: (key: string, value: string) => void (kept[key] = value),
  removeItem: (key: string) => void delete kept[key],
};

function open(platform = "sleeper", asked: string[] = []) {
  const body = (url: string): unknown => {
    if (url.includes("/board/notes")) {
      return [
        { playerId: `${platform}:11`, tag: "target", note: "" },
        { playerId: "12", tag: "target", note: "" },
        { playerId: "13", tag: "avoid", note: "" },
      ];
    }
    if (url.includes("/ages/yours")) {
      return {
        players: [11, 12].map((n) => ({
          playerId: String(n),
          name: `Mine ${n}`,
          position: "RB",
          team: "KC",
          age: 29,
        })),
      };
    }
    if (url.includes("/ages/seasons")) {
      return { rows: [aged("In the twelve", 1), aged("Outside it", 20)] };
    }
    return ANSWER;
  };
  return render(
    <AgesApp
      serverUrl="https://h.example"
      storage={storage}
      fetch={(url) => {
        asked.push(url);
        return Promise.resolve(new Response(JSON.stringify(body(url))));
      }}
    />,
  );
}

describe("the bars", () => {
  it("reach the age one of yours will be", () => {
    const mine = [{ playerId: "1", name: "A", position: "RB", team: null, age: 29 }];
    expect(rowsOf([bar(25)], mine).map((b) => b.age)).toEqual([25, 26, 27, 28, 29]);
  });
});

describe("the page", () => {
  it("marks two of yours on one age, from your list, without the one avoided", async () => {
    const asked: string[] = [];
    open("sleeper", asked);
    await waitFor(() => screen.getByRole("button", { name: "Mine 11, player details" }));
    expect(screen.getByRole("button", { name: "Mine 12, player details" })).toBeTruthy();
    expect(screen.getByText(/Players on your list/)).toBeTruthy();
    expect(asked.find((url) => url.includes("/ages/yours"))).toContain("players=11%2C12");
  });

  it("shows a share only with fifteen seasons or more", async () => {
    open();
    await waitFor(() => screen.getAllByText("55%"));
    expect(screen.getAllByText("2 of 4").length).toBe(2);
  });

  it("has nothing to open on a bar that shows none", async () => {
    open();
    const none = await waitFor(() =>
      screen.getByRole("button", { name: "Running backs, age 27 0" }),
    );
    expect((none as HTMLButtonElement).disabled).toBe(true);
  });

  it("opens a bar to the players of the best twelve", async () => {
    open();
    const button = await waitFor(() =>
      screen.getByRole("button", { name: "Running backs, age 25 2" }),
    );
    fireEvent.click(button);
    await waitFor(() => screen.getByRole("link", { name: "In the twelve" }));
    expect(screen.queryByRole("link", { name: "Outside it" })).toBeNull();
    expect(screen.getByRole("link", { name: "Old RB" }).getAttribute("href")).toBe(
      "/app/seasons/?player=00-0000003&position=RB",
    );
  });
});

import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { FreePlayersAnswer, SidePlayerOut } from "../src/core/api.gen";
import { yourBench } from "../src/league/your-bench";
import { YourBench } from "../src/league/YourBench";

afterEach(cleanup);

function side(
  id: string,
  position: string,
  week: number,
  ahead: number,
  more: Partial<SidePlayerOut> & { readonly unrated?: boolean } = {},
): SidePlayerOut {
  const { unrated, ...rest } = more;
  return {
    player: {
      playerId: id,
      name: `Player ${id}`,
      position,
      team: "KC",
      injury: null,
      projected: week,
      ...(unrated === true ? { unrated } : {}),
    } as SidePlayerOut["player"],
    ahead,
    state: "ahead",
    reserve: false,
    ...rest,
  };
}

const answer = (mine: SidePlayerOut[], best: SidePlayerOut[], weeks = 4): FreePlayersAnswer =>
  ({ weeks, mine, best }) as unknown as FreePlayersAnswer;

const ids = (rows: readonly { readonly side: SidePlayerOut }[]): string[] =>
  rows.map((row) => row.side.player.playerId);

const MINE = [
  side("start", "RB", 15, 60),
  side("low", "RB", 9, 20),
  side("bye", "RB", 0, 30, { state: "bye" }),
  side("level", "RB", 9, 25),
  side("hurt", "RB", 0, 1, { reserve: true }),
  side("odd", "LB", 0, 0, { unrated: true }),
];
const BEST = [
  side("free", "RB", 8, 37.8),
  side("today", "RB", 12, 14),
  side("done", "RB", 30, 5, { state: "started" }),
];

describe("yourBench", () => {
  it("splits starters and reserve off and puts the least first", () => {
    const found = yourBench(answer(MINE, BEST), ["start"], "ahead");
    expect(ids(found.bench)).toEqual(["low", "level", "bye", "odd"]);
    expect(ids(found.starters)).toEqual(["start"]);
    expect(ids(found.reserve)).toEqual(["hurt"]);
  });

  it("settles a tie by the other number", () => {
    const found = yourBench(answer(MINE, BEST), ["start"], "week");
    expect(ids(found.bench)).toEqual(["bye", "low", "level", "odd"]);
  });

  it("sets each beside the best free one of his position in the same number", () => {
    const ahead = yourBench(answer(MINE, BEST), [], "ahead").bench;
    const low = ahead.find((row) => row.side.player.playerId === "low");
    expect([low?.free?.points, low?.better]).toEqual([37.8, true]);
    const week = yourBench(answer(MINE, BEST), [], "week").bench;
    // Whose game is over can't help this week.
    expect(week.find((row) => row.side.player.playerId === "low")?.free?.points).toBe(12);
  });

  it("has no free player for a position nobody is free at, and no number when unrated", () => {
    const odd = yourBench(answer(MINE, BEST), [], "ahead").bench.at(-1);
    expect([odd?.points, odd?.free, odd?.better]).toEqual([null, null, false]);
  });
});

describe("the card", () => {
  const card = (order: "week" | "ahead", platform: "sleeper" | "espn", weeks = 4) =>
    render(
      <YourBench
        answer={answer(MINE, BEST, weeks)}
        starters={["start"]}
        order={order}
        platform={platform}
      />,
    );

  it("says what the numbers count and links the two to Compare on Sleeper", () => {
    card("ahead", "sleeper");
    expect(screen.getByText("Points expected over the next 4 weeks, least first.")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Compare Player free beside Player low" });
    expect(link.getAttribute("href")).toBe("/app/start/?players=low.free");
  });

  it("names no Compare link on ESPN, whose ids that page doesn't know", () => {
    card("week", "espn");
    expect(screen.getByText("Points expected this week, least first.")).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("is not there without a roster", () => {
    const { container } = render(
      <YourBench answer={answer([], [])} starters={[]} order="ahead" platform="sleeper" />,
    );
    expect(container.firstChild).toBeNull();
  });
});

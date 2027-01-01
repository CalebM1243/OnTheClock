// "Just now" under the score on This week (issue #2007).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, MomentOut } from "../src/core/api.gen";
import { JustNow } from "../src/league/JustNow";
import { JustNowLater } from "../src/league/JustNowLater";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const NOW = Date.parse("2026-12-27T19:00:00Z");
const man = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "WR",
  team: "PHI",
  injury: null,
  projected: 10,
  low: 3,
  high: 20,
});
const moment = (n: number, over: Partial<MomentOut> = {}): MomentOut => ({
  at: "2026-12-27T18:58:00Z",
  playerId: "a",
  side: "mine",
  words: `${n}-yard catch`,
  points: 2.5,
  ...over,
});
const answer = (moments?: readonly MomentOut[]) => ({
  week: 16,
  current: true,
  mine: { name: "Lambs", teamId: "1", shown: "set", projected: 1, scored: 1, bench: [] },
  theirs: { name: "Rams", teamId: "2", shown: "set", projected: 1, scored: 1, bench: [] },
  seats: [{ slot: "WR", mine: man("a", "Ann Ace"), theirs: man("b", "Bo Beam") }],
  ...(moments && { moments, momentsSince: "2026-12-27T18:00:00Z" }),
});
const LINEUP = { opponent: "Rams" } as unknown as LineupOut;

function draw(moments?: readonly MomentOut[], lineup: LineupOut = LINEUP) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    return Promise.resolve({ status: 200, json: () => Promise.resolve(answer(moments)) });
  };
  const props = {
    serverUrl: "https://x.test",
    fetch,
    token: "t",
    platform: "sleeper" as const,
    leagueId: "1",
    username: "me",
    now: NOW,
  };
  const view = render(<JustNow {...props} lineup={lineup} />);
  return { asked, view, props };
}

const rows = (): string[] =>
  [...document.querySelectorAll(".otjn-row")].map((row) =>
    (row.textContent ?? "").replace(/\s+/g, " ").trim(),
  );

describe("just now", () => {
  it("draws nothing with nothing to say", async () => {
    for (const moments of [undefined, []]) {
      const { asked, view } = draw(moments);
      await waitFor(() => expect(asked).toHaveLength(1));
      expect(view.container.querySelector(".otjn")).toBeNull();
      cleanup();
    }
  });

  it("says one line: the words, whose he is, the points and how long ago", async () => {
    draw([moment(9, { side: "theirs", playerId: "b", points: -6, words: "Taken back: catch" })]);
    await screen.findByRole("heading", { name: "Just now" });
    expect(rows()).toEqual([
      expect.stringContaining("Taken back: catchTheirs · B. Beam · 2 min ago"),
    ]);
    expect(rows()[0]).toContain("−6.0");
    expect(document.querySelector(".otjn-row")?.getAttribute("data-side")).toBe("theirs");
    expect(document.querySelector(".otjn .otl-note")?.textContent).toMatch(/^Since \d/);
    expect(screen.queryByRole("button", { name: "Show all" })).toBeNull();
  });

  it("shows the newest three, and the rest when asked", async () => {
    draw([1, 2, 3, 4, 5].map((n) => moment(n)));
    fireEvent.click(await screen.findByRole("button", { name: "Show all" }));
    expect(rows()).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(rows()).toHaveLength(3);
  });

  it("asks again with each newer answer of the tab", async () => {
    const { asked, view, props } = draw([moment(1)]);
    await screen.findByRole("heading", { name: "Just now" });
    view.rerender(<JustNow {...props} lineup={{ ...LINEUP }} />);
    await waitFor(() => expect(asked).toHaveLength(2));
  });

  it("is gone, and asks nothing, when no game is on", () => {
    const fetch = vi.fn();
    render(
      <JustNowLater
        serverUrl=""
        fetch={fetch}
        token=""
        platform="sleeper"
        leagueId="1"
        username={null}
        lineup={LINEUP}
        now={NOW}
      />,
    );
    expect(document.body.textContent).toBe("");
    expect(fetch).not.toHaveBeenCalled();
  });
});

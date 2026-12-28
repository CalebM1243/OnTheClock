/** The trending page (#2199). Made-up leagues and players. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { freeWords, TrendingApp } from "../src/trending/TrendingApp";

afterEach(cleanup);

const player = (playerId: string, name: string, position: string, count: number) => ({
  playerId,
  name,
  position,
  team: "KC",
  injury: null,
  count,
  opponent: "vs BUF",
  fact: playerId === "1" ? "Pat Starter is out" : null,
});

const LISTS = {
  hours: 24,
  week: 9,
  added: [player("1", "Ann Back", "RB", 5000), player("2", "Bo Wide", "WR", 40)],
  dropped: [player("3", "Cy Tight", "TE", 90)],
};

const league = (leagueId: string, known: boolean, free: string[]) => ({
  platform: "sleeper" as const,
  leagueId,
  known,
  free,
  ids: {},
});

function page(status = 200): void {
  const stored = new Map([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} })],
  ]);
  render(
    <TrendingApp
      serverUrl="https://site.test"
      storage={{
        getItem: (key) => stored.get(key) ?? null,
        setItem: (key, value) => void stored.set(key, value),
      }}
      fetch={(url) =>
        Promise.resolve(
          url.endsWith("/api/v1/trending")
            ? new Response(JSON.stringify(status === 200 ? LISTS : { detail: "x" }), { status })
            : new Response("{}", { status: 404 }),
        )
      }
    />,
  );
}

describe("the trending page", () => {
  it("lists the added, the fact and the credit, and turns to the dropped", async () => {
    page();
    await screen.findByText("Ann Back");
    expect(screen.getByText("Pat Starter is out")).toBeTruthy();
    expect(screen.getByText("Adds and drops on Sleeper, last 24 hours.")).toBeTruthy();
    expect(screen.queryByText("Cy Tight")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dropped" }));
    expect(screen.getByText("Cy Tight")).toBeTruthy();
  });

  it("filters by position", async () => {
    page();
    await screen.findByText("Ann Back");
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "WR" } });
    expect(screen.queryByText("Ann Back")).toBeNull();
    expect(screen.getByText("Bo Wide")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "K" } });
    expect(screen.getByText("Nobody at this position right now.")).toBeTruthy();
  });

  it("says when the list can't be read, and offers to try again", async () => {
    page(503);
    await waitFor(() => expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy());
  });

  it("counts only the leagues that could be read", () => {
    const leagues = [league("1", true, ["7"]), league("2", true, []), league("3", false, [])];
    expect(freeWords("7", leagues)).toBe("Free in 1 of your 2 leagues");
    expect(freeWords("8", leagues)).toBeNull();
    expect(freeWords("7", [league("1", true, ["7"])])).toBe("Free in your league");
    expect(freeWords("7", [league("1", false, [])])).toBeNull();
  });
});

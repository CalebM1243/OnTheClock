// @vitest-environment happy-dom
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NflGameOut } from "../src/core/api.gen";
import { OnlyPages } from "../src/league/limit";
import { gamesToday, useWatchRow } from "../src/league/WatchRow";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

/** Sunday 5 September 2027, in the reader's own time. */
const SUNDAY = new Date(2027, 8, 5, 15, 0).getTime();
const at = (day: number, hour: number, state = "before"): NflGameOut =>
  ({ kickoff: new Date(2027, 8, day, hour, 0).toISOString(), state }) as NflGameOut;

describe("the way to Your Sunday", () => {
  it.each([
    ["a game to come today", [at(5, 19)], true],
    ["one on", [at(5, 12, "on")], true],
    ["all of today's over", [at(5, 12, "over"), at(6, 19)], false],
    ["today's postponed", [at(5, 12, "postponed")], false],
    ["only tomorrow's", [at(6, 19)], false],
    ["no kickoff known", [{ kickoff: null, state: "before" } as NflGameOut], false],
  ])("has a row with %s: %#", (_, games, want) => {
    expect(gamesToday(games, SUNDAY)).toBe(want);
  });

  function Row({ fetch }: { readonly fetch: LeagueFetch }) {
    return useWatchRow({ fetch, serverUrl: "https://x.test", token: "t", now: () => SUNDAY });
  }

  const show = (sample: boolean) => {
    const fetch = vi.fn(() =>
      Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ week: 1, games: [at(5, 19)], asOf: null }),
      }),
    );
    render(
      <OnlyPages.Provider value={sample ? new Set<string>() : null}>
        <Row fetch={fetch} />
      </OnlyPages.Provider>,
    );
    return fetch;
  };

  it("names the day and leads to the page", async () => {
    show(false);
    const link = await screen.findByRole("link");
    expect(link.textContent).toBe("Your Sunday: what to watch now");
    expect(link.getAttribute("href")).toBe("/app/sunday-plan/");
  });

  it("asks nothing in the sample league", () => {
    expect(show(true)).not.toHaveBeenCalled();
    expect(screen.queryByRole("link")).toBeNull();
  });
});

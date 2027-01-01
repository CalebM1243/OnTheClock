/** A page that didn't load names itself and says it once, with the league's bar above it
 * staying quiet and one "Try again" asking for both (issue #2980). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { useState } from "preact/hooks";
import type { JSX } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Transactions, type TransactionsProps } from "../src/league/Transactions";
import { LeagueBar } from "../src/site/LeagueBar";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { OUR_SIDE, Problem } from "../src/site/Problem";

afterEach(cleanup);

const down = () =>
  Promise.resolve({ status: 503, ok: false, json: () => Promise.resolve({ detail: "" }) });

const never = () => new Promise<never>(() => undefined);

const PAGES = [
  ["standings", "the standings"],
  ["luck", "the luck page"],
  ["managers", "the managers page"],
  ["recap", "the season recap"],
  ["regret", "lineup regret"],
  ["whatif", "the what if page"],
  ["weekly", "the week by week race"],
  ["stars", "the all-league team"],
  ["moves", "trades and pickups"],
] as const;

describe("the pages drawn from the graded moves", () => {
  const page = (as: (typeof PAGES)[number][0], fetch: unknown) => (
    <Transactions
      serverUrl="https://otc.example"
      fetch={fetch as TransactionsProps["fetch"]}
      token="k"
      platform="sleeper"
      leagueId="1180000000000000001"
      onKey={() => undefined}
      as={as}
    />
  );

  it.each(PAGES)("%s says its own name while it loads and when it fails", async (as, what) => {
    render(page(as, never));
    expect(screen.getByText(`Reading ${what}…`)).toBeTruthy();
    cleanup();
    render(page(as, down));
    expect(await screen.findByText(`We couldn't load ${what}`)).toBeTruthy();
    expect(screen.queryByText(/your league's moves/)).toBeNull();
  });
});

describe("the league's bar above a page that failed", () => {
  const UNREAD: LeagueSetup = {
    ...DEFAULT_SETUP,
    source: { kind: "sleeper", id: "1180000000000000001" },
    settingsRead: false,
  };

  function show(failedPage: boolean, fetch: unknown, retry = vi.fn()) {
    // The league picked on the League page, which these settings stand in for.
    const data: Record<string, string> = {
      "ontheclock.league.v1": JSON.stringify({
        leagueId: "1180000000000000001",
        username: "someone",
        name: "Office League",
      }),
    };
    const storage = {
      getItem: (key: string) => data[key] ?? null,
      setItem: (key: string, value: string) => void (data[key] = value),
    };
    function Page(): JSX.Element {
      const [setup, setSetup] = useState(UNREAD);
      return (
        <>
          <LeagueBar
            setup={setup}
            onChange={setSetup}
            storage={storage}
            serverUrl="https://otc.example"
            token="k"
            fetch={fetch as never}
          />
          {failedPage ? (
            <Problem page what="the schedule" message={OUR_SIDE} onRetry={retry} />
          ) : null}
        </>
      );
    }
    render(<Page />);
    return retry;
  }

  // Only the read that fills in the league's settings, which Try again asks for again. The
  // bar's quiet reads of other things about this league (its ticks, #2979; its format) may
  // or may not have landed by the time we look.
  const leagueReads = (fetch: ReturnType<typeof vi.fn>): number =>
    fetch.mock.calls.filter(([url]) => String(url).includes("/keepers/sleeper/1180000000000000001"))
      .length;

  it("shows no size that nobody read", () => {
    show(false, never);
    expect(screen.getByText("Settings not read yet")).toBeTruthy();
    expect(screen.queryByText(/10 teams/)).toBeNull();
  });

  it("speaks when only its own read failed", async () => {
    show(false, vi.fn(down));
    expect(await screen.findByText(/Something went wrong on our side/)).toBeTruthy();
  });

  it("stays quiet when the page says it, and one Try again asks for both", async () => {
    const fetch = vi.fn(down);
    const retry = show(true, fetch);
    await waitFor(() => expect(leagueReads(fetch)).toBe(1));
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.getAllByText(/Something went wrong on our side/)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(leagueReads(fetch)).toBe(2));
  });
});

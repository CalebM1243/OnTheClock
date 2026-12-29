/** Leagues where nobody has traded: no empty pages (issue #1452). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { CardMoveOut, TransactionCard } from "../src/core/api.gen";
import { buildAwards } from "../src/league/recap-text";
import { ShowAll } from "../src/league/ShowAll";
import { Transactions } from "../src/league/Transactions";

afterEach(cleanup);

const move = (kind: CardMoveOut["kind"], player: string, swing: number): CardMoveOut => ({
  kind,
  week: 3,
  winner: null,
  swing,
  sides: [
    {
      team: 1,
      gets: [player],
      gives: [],
      gain: swing,
      weeks: 4,
      firstWeek: 3,
      getsPlayers: [],
      givesPlayers: [],
      trail: [swing],
      trailWeeks: [3],
    },
  ],
});
const card = (moves: readonly CardMoveOut[], more: Partial<TransactionCard> = {}) => ({
  whatif: null,
  luck: { teams: [], weeks: [1] },
  regret: null,
  readAt: null,
  profiles: [],
  teamNames: {},
  weeksGraded: 6,
  moves,
  teams: [{ team: 1, trades: 0, waivers: 9, total: 9, moves: 1 }],
  ...more,
});
const PICKUPS = [move("waiver", "Good Add", 12.5), move("free_agent", "Idle Add", 0)];

function show(body: TransactionCard, as?: "whatif", platform: "sleeper" | "espn" = "sleeper") {
  return render(
    <Transactions
      serverUrl="https://x.test"
      token="league-token-0123456789"
      platform={platform}
      leagueId="1180208371531350016"
      onKey={() => undefined}
      fetch={() => Promise.resolve({ status: 200, json: () => Promise.resolve(body) })}
      {...(as === undefined ? {} : { as })}
    />,
  );
}

describe("What if without a trade", () => {
  it("says what the page is for", async () => {
    show(card(PICKUPS), "whatif");
    expect(await screen.findByText("Nothing to undo yet")).toBeTruthy();
    expect(screen.getByText(/first one that swaps players/)).toBeTruthy();
  });

  it("promises nothing where trades are off or past the deadline", async () => {
    show(card(PICKUPS, { tradesClosed: true }), "whatif");
    expect(await screen.findByText(/There were none this season/)).toBeTruthy();
  });

  it("knows a trade for picks only from no trade at all", async () => {
    show(card(PICKUPS, { ungradedTrades: 1 }), "whatif");
    expect(await screen.findByText(/first one that swaps players/)).toBeTruthy();
  });
});

describe("Trades and pickups without a trade", () => {
  it("puts the pickups first and the trades in one line at the end", async () => {
    const { container } = show(card(PICKUPS));
    expect(await screen.findByText("No trades to grade yet.")).toBeTruthy();
    expect(screen.queryByText("Trades, biggest gap first")).toBeNull();
    const titles = [...container.querySelectorAll("h2")].map((h) => h.textContent);
    expect(titles.slice(0, 2)).toEqual([
      "League leaderboard",
      "Best waiver and free-agent pickups",
    ]);
  });

  it("shows a pickup who added nothing as a quiet 0", async () => {
    const { container } = show(card(PICKUPS));
    await screen.findByText("Idle Add");
    expect(container.querySelector("[data-tone='none']")?.textContent?.trim()).toBe("0");
    expect(screen.queryByText("0.0 pts")).toBeNull();
  });

  it("keeps the usual order with one trade", async () => {
    show(card([...PICKUPS, move("trade", "Star", 5)]));
    expect(await screen.findByText("Trades, biggest gap first")).toBeTruthy();
    expect(screen.queryByText("No trades to grade yet.")).toBeNull();
  });

  it("is one plain block while there is no move at all", async () => {
    show(card([]));
    expect(await screen.findByText("Nothing to grade yet")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("small counts", () => {
  it.each([
    [0, 0, false],
    [8, 8, false],
    [9, 9, false],
    [10, 10, false],
    [11, 8, true],
  ])("of %i rows shows %i", (count, rows, button) => {
    const { container } = render(
      <ShowAll items={Array.from({ length: count }, (_, i) => i)} what="pickups">
        {(shown) => (
          <ol>
            {shown.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ol>
        )}
      </ShowAll>,
    );
    expect(container.querySelectorAll("li")).toHaveLength(rows);
    expect(screen.queryByRole("button") !== null).toBe(button);
  });

  it("says 1 move, not 1 moves", () => {
    const awards = buildAwards({
      transactions: card(PICKUPS),
      teamName: (team) => `Team ${team}`,
    });
    expect(awards.find((a) => a.id === "market")?.detail).toBe(
      "1 move, trades and pickups together.",
    );
  });
});

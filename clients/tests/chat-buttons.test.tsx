/** "Copy for the chat" on Standings, Power rankings, Playoff odds and Luck (issue #2315). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LuckOut } from "../src/core/api.gen";
import { chatLeague } from "../src/league/ChatCopy";
import { CopyText } from "../src/league/CopyText";
import { LuckPanel } from "../src/league/Luck";
import { StandingsPanel } from "../src/league/Standings";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const team = (id: number, wins: number, luck: number) => ({
  team: id,
  wins,
  losses: 4 - wins,
  ties: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: wins - luck,
  luck,
  pointsFor: 1000 + id,
  pointsAgainst: 900,
  byWeek: [],
});

const LUCK: LuckOut = { weeks: [1, 2, 3, 4], teams: [team(1, 4, 1.5), team(2, 1, -1.5)] };
const CHAT = { league: "Sunday League", label: (id: number): string => `Team ${id}` };
const marked = (id: number): string => `Team ${id}${id === 1 ? " (you)" : ""}`;

function clipboard(): ReturnType<typeof vi.fn> {
  const write = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { clipboard: { writeText: write } });
  return write;
}

const copied = (write: ReturnType<typeof vi.fn>): string => {
  fireEvent.click(screen.getByRole("button", { name: "Copy for the chat" }));
  return write.mock.calls[0]?.[0] as string;
};

describe("Copy for the chat", () => {
  it.each([1, null])("copies the standings as listed (your team: %s)", (mine) => {
    const write = clipboard();
    render(<StandingsPanel luck={LUCK} label={marked} mine={mine} chat={CHAT} />);
    expect(copied(write)).toBe(
      [
        "Sunday League: standings after 4 weeks",
        "1. Team 1 4-0, 1,001.0 pts",
        "2. Team 2 1-3, 1,002.0 pts",
        `${location.origin}/app/league/#standings`,
      ].join("\n"),
    );
  });

  it("copies luck without (you)", () => {
    const write = clipboard();
    render(<LuckPanel luck={LUCK} label={marked} mine={1} chat={CHAT} />);
    const text = copied(write);
    expect(text).toContain("Team 1 +1.5 wins");
    expect(text).not.toContain("(you)");
    expect(text.endsWith("/app/league/#luck")).toBe(true);
  });

  it("has no button without the facts for the text", () => {
    render(<LuckPanel luck={LUCK} label={marked} />);
    expect(screen.queryByRole("button", { name: "Copy for the chat" })).toBeNull();
  });

  it("stops saying Copied once the words change", async () => {
    clipboard();
    const view = render(<CopyText text="one" label="Copy" name="Words" />);
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    await screen.findByRole("button", { name: "Copied" });
    view.rerender(<CopyText text="two" label="Copy" name="Words" />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy());
  });

  it("names the league only when the saved one is the one shown", () => {
    const saved = JSON.stringify({ leagueId: "123456", username: "sam", name: "Sunday League" });
    const store = { getItem: () => saved };
    expect(chatLeague(store, "sleeper", "123456")).toBe("Sunday League");
    expect(chatLeague(store, "sleeper", "999999")).toBeNull();
    expect(chatLeague(store, "espn", "123456")).toBeNull();
    expect(chatLeague(undefined, "sleeper", "123456")).toBeNull();
  });
});

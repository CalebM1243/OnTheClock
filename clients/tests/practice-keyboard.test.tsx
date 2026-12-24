/** Practice drafts by keyboard and screen reader (#1202): where focus goes, what is said. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import type { PracticeFetch, PracticeState } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
beforeEach(() => {
  window.scrollTo = () => undefined;
});

const BASE = "https://otc.example";
const DRAFT = `practice-${"ab12".repeat(8)}`;
const PLAYERS = [
  { playerId: "1", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2.1 },
  { playerId: "2", name: "Bijan Robinson", position: "RB", nflTeam: "ATL", adp: 1.4 },
  { playerId: "3", name: "Bowers", position: "TE", nflTeam: "LV", adp: 9.5 },
];

function snake(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: DRAFT,
    slot: 3,
    managerId: "m3",
    teams: 8,
    rounds: 15,
    picksMade: 2,
    totalPicks: 120,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
    clockTeam: "You",
    recent: [],
    mine: [
      {
        pickNo: 1,
        round: 1,
        team: "You",
        isYou: true,
        name: "Bijan Robinson",
        position: "RB",
        price: null,
        playerId: null,
        nflTeam: null,
      },
    ],
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
    ...extra,
  };
}

function open(state: PracticeState, searched: string[] = []): void {
  const data: Record<string, string> = { "ontheclock.practice.v1": DRAFT };
  const storage: TextStore = {
    getItem: (k) => data[k] ?? null,
    setItem: (k, v) => void (data[k] = v),
  };
  const fetch: PracticeFetch = (url) => {
    if (url.includes("/players")) {
      searched.push(url);
      const q = new URL(url).searchParams.get("q")?.toLowerCase() ?? "";
      const players = PLAYERS.filter((p) => p.name.toLowerCase().includes(q));
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ players }) });
    }
    return Promise.resolve({ status: 200, json: () => Promise.resolve(state) });
  };
  render(
    <PracticeApp
      serverUrl={BASE}
      storage={storage}
      fetch={fetch}
      createClient={() => ({
        start: () => undefined,
        stop: () => undefined,
        retry: () => undefined,
      })}
    />,
  );
}

describe("the order of the page", () => {
  it("puts the advice before the board, so a keyboard reaches it first", async () => {
    open(snake());
    const board = await screen.findByRole("region", { name: "Practice draft" });
    const advice = document.querySelector(".otp-advice");
    expect(advice).not.toBeNull();
    expect(advice!.compareDocumentPosition(board) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("where focus goes", () => {
  it("lands on the draft's heading when the draft opens", async () => {
    open(snake());
    const heading = await screen.findByRole("heading", { name: "Practice draft" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
  });

  it("goes to the question when 'New draft' asks, and back to 'New draft' on Stay and Escape", async () => {
    open(snake());
    const heading = await screen.findByRole("heading", { name: "Practice draft" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    const button = await screen.findByRole("button", { name: "New draft" });
    fireEvent.click(button);
    const ask = await screen.findByRole("group", { name: /^Leave this draft\?/ });
    await waitFor(() => expect(document.activeElement).toBe(ask));
    fireEvent.click(screen.getByRole("button", { name: "Stay" }));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "New draft" })),
    );
    fireEvent.click(screen.getByRole("button", { name: "New draft" }));
    const again = await screen.findByRole("group", { name: /^Leave this draft\?/ });
    fireEvent.keyDown(again, { key: "Escape" });
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "New draft" })),
    );
  });
});

describe("what is said", () => {
  it("makes the page's turn line a place to focus, not a live region", async () => {
    open(snake());
    const line = await screen.findByText(/You're on the clock\./);
    const box = line.closest(".otp-status") as HTMLElement;
    expect(box.getAttribute("role")).not.toBe("status");
    expect(box.tabIndex).toBe(-1);
    expect(box.getAttribute("aria-labelledby")).toBe(box.id);
  });

  it("says how many players the search left, once, after the last key", async () => {
    open(snake());
    await screen.findByText("Ja'Marr Chase");
    const said = (): string => document.querySelector(".otp-sr")?.textContent ?? "";
    expect(said()).toBe("");
    vi.useFakeTimers();
    const box = screen.getByRole("searchbox", { name: "Search players" });
    fireEvent.input(box, { target: { value: "bo" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    fireEvent.input(box, { target: { value: "bow" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    expect(said()).toBe("");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(said()).toBe("1 player");
    fireEvent.input(box, { target: { value: "zzz" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(said()).toBe("No players");
  });
});

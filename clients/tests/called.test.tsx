/** "Did we call it?" in the report of a finished draft (issue #3048). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CalledAnswer, CalledCard, DraftSnapshot } from "../src/core/api.gen";
import type { DraftStore } from "../src/core/state";
import { Called } from "../src/report/Called";
import {
  calledPath,
  chanceWords,
  firstGuess,
  hardest,
  headline,
  sinceWords,
} from "../src/report/calls";
import { demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const snapshot = demoState().live!.snapshot;

function card(over: Partial<CalledCard> = {}): CalledCard {
  return {
    kind: "league",
    since: 1,
    picks: 144,
    first: 30,
    three: 61,
    averageFirst: 24,
    averageThree: 49,
    rounds: [{ of: 1, picks: 9, ours: 6, average: 5 }],
    teams: [
      { of: 1, picks: 16, ours: 8, average: 5 },
      { of: 2, picks: 16, ours: 3, average: 5 },
      { of: 3, picks: 2, ours: 0, average: 0 },
    ],
    best: [{ pickNo: 34, slot: 2, name: "Jake Passer", position: "QB", chance: 0.41 }],
    missed: [{ pickNo: 12, slot: 1, name: "Sam Runner", position: "RB", chance: 0.004 }],
    ...over,
  };
}

function at(context: Partial<DraftSnapshot["context"]>): DraftSnapshot {
  return { ...snapshot, context: { ...snapshot.context, ...context } };
}

describe("the words", () => {
  it("put whoever named more first, in the same line", () => {
    expect(headline(card())).toBe(
      "We named 61 of 144 picks in our first three guesses. Average pick order would have named 49.",
    );
    expect(headline(card({ averageThree: 70 }))).toBe(
      "Average pick order named 70 of 144 picks in its first three guesses. We named 61.",
    );
    expect(headline(card({ averageThree: 61 }))).toContain("would have named just as many");
  });

  it("give no percent on fewer than 50 picks", () => {
    expect(firstGuess(card())).toContain("30 (21%)");
    expect(firstGuess(card({ picks: 49 }))).not.toContain("%");
    expect(firstGuess(card({ picks: 50 }))).toContain("%");
  });

  it("name the hardest team to read, not one with a few picks", () => {
    expect(hardest(card(), snapshot)).toMatch(/^Hardest to read: .+\. We named 3 of their 16/);
    const alike = card().teams.map((team) => ({ ...team, picks: 16, ours: 4 }));
    expect(hardest(card({ teams: alike }), snapshot)).toBeNull();
  });

  it("say from which pick on, and chances with their ends in words", () => {
    expect(sinceWords(card())).toBeNull();
    expect(sinceWords(card({ since: 21 }))).toContain("at pick 21");
    expect([0.004, 0.41, 0.996].map(chanceWords)).toEqual(["under 1%", "41%", "over 99%"]);
  });
});

describe("where the card is asked for", () => {
  it("a Sleeper draft by its number, an ESPN draft by its league, an auction nowhere", () => {
    const { settings } = snapshot.context;
    const base = { draftId: "9", leagueId: "55", season: "2027" };
    const snake = { ...settings, draftType: "snake" as const };
    expect(calledPath(at({ ...base, platform: "sleeper", settings: snake }))).toBe(
      "/api/v1/called/sleeper/9?season=2027",
    );
    expect(calledPath(at({ ...base, platform: "espn", settings: snake }))).toBe(
      "/api/v1/called/espn/55?season=2027",
    );
    const auction = { ...settings, draftType: "auction" as const };
    expect(calledPath(at({ ...base, settings: auction }))).toBeNull();
  });
});

describe("the card", () => {
  function show(...answers: readonly unknown[]) {
    const left = [...answers];
    const fetch = vi.fn(() => {
      const next = left.length > 1 ? left.shift() : left[0];
      return Promise.resolve(new Response(JSON.stringify(next), { status: 200 }));
    });
    const store = { state: demoState() } as unknown as DraftStore;
    const from = { serverUrl: "https://example.test", token: "t", fetch };
    return { fetch, ...render(<Called from={from} store={store} />) };
  }
  const ready: CalledAnswer = { status: "ready", card: card() };

  it("shows the counts, the calls and that one draft is luck to a good part", async () => {
    show(ready);
    await screen.findByText(/We named 61 of 144 picks/);
    expect(screen.getByText("Jake Passer")).toBeTruthy();
    expect(screen.getByText("under 1%")).toBeTruthy();
    expect(screen.getByText(/one draft is luck/)).toBeTruthy();
    expect(screen.getByText(/Round 1: we named 6 of 9 picks, average pick order 5/)).toBeTruthy();
  });

  it("asks again while the picks are being counted, then stops", async () => {
    vi.useFakeTimers();
    const { fetch } = show({ status: "working", card: null }, ready);
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByRole("status").textContent).toContain("Counting");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(screen.getByText(/We named 61/)).toBeTruthy();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("is not there without a count, or for an answer it can't read", async () => {
    for (const answer of [{ status: "none", card: null }, [], { status: "ready", card: {} }]) {
      const { container, fetch, unmount } = show(answer);
      await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
      await new Promise((resolve) => setTimeout(resolve, 5));
      expect(container.childElementCount).toBe(0);
      unmount();
    }
  });
});

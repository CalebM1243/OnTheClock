/** Goals for next season (#3049). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { GoalLine, GoalList } from "../src/league/GoalCards";
import { moveGoals, offeredGoals } from "../src/league/goals";
import type { TabProps } from "../src/league/types";
import { useGoals } from "../src/league/use-goals";

afterEach(cleanup);

const team = (id: number, started: number, drafted: number, added: number) => ({
  team: id,
  started,
  could: { drafted, added },
  best: {},
});

/** Yours is team 1: worst draft, second worst pickups, the most left on the bench. */
const CARD = {
  season: 2026,
  mine: 1,
  moves: [],
  teams: [],
  weeksGraded: 1,
  gap: [team(1, 900, 800, 300), team(2, 1300, 1000, 400), team(3, 1200, 1100, 200)],
} as unknown as TransactionCard;

type Kept = { season: number | null; goals: { id: string; text: string }[] };

/** The goals the server holds, by league. */
function server(kept: Map<string, Kept>, card: TransactionCard | null = null) {
  return vi.fn((url: string, init?: { method?: string; body?: string }) => {
    const reply = (body: unknown) =>
      Promise.resolve({ status: 200, ok: true, json: () => Promise.resolve(body) });
    if (url.includes("/transactions")) return reply(card);
    const league = decodeURIComponent(url.split("/goals/")[1] ?? "");
    if (init?.method === "PUT") kept.set(league, JSON.parse(init.body ?? "{}") as Kept);
    return reply(kept.get(league) ?? { season: null, goals: [] });
  });
}

const tab = (fetch: ReturnType<typeof server>): TabProps =>
  ({
    serverUrl: "",
    fetch,
    token: "t",
    platform: "espn",
    storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
  }) as unknown as TabProps;

describe("what is offered", () => {
  it("is from the parts in the lower half, each with its number, furthest behind first", () => {
    const goals = offeredGoals(CARD, 1);
    expect(goals.map((g) => g.id)).toEqual(["drafted", "lineups"]);
    expect(goals[1]?.text).toBe("Start your best lineup: 200 points stayed on your bench");
    expect(goals[0]?.text).toContain("167 points less than the league's average");
    expect(offeredGoals(CARD, 2)).toEqual([]);
    expect(offeredGoals(null, 1)).toEqual([]);
  });
});

it("keeps a goal with one tap and drops it with one", async () => {
  const kept = new Map<string, Kept>();
  render(<GoalList {...tab(server(kept))} leagueId="5" card={CARD} team={1} />);
  const keep = await screen.findAllByRole("button", { name: "Keep this goal" });
  fireEvent.click(keep[0] as HTMLElement);
  await screen.findByRole("button", { name: "Done" });
  expect(kept.get("espn:5")).toMatchObject({ season: 2026, goals: [{ id: "drafted" }] });
  fireEvent.click(screen.getByRole("button", { name: "Drop it" }));
  await waitFor(() => expect(kept.get("espn:5")?.goals).toEqual([]));
});

function Line({ fetch }: { readonly fetch: ReturnType<typeof server> }) {
  const props = tab(fetch);
  return <GoalLine {...props} leagueId="5" kept={useGoals(props, "espn:5")} />;
}

it("shows a goal in the renewed ESPN league's next season, with how it stands", async () => {
  const kept = new Map([
    ["espn:5", { season: 2026, goals: [{ id: "lineups", text: "Start your best lineup" }] }],
  ]);
  const next = { ...CARD, season: 2027 } as TransactionCard;
  render(<Line fetch={server(kept, next)} />);
  await screen.findByText("Goal: Start your best lineup. 200 points on your bench so far.");
});

it("moves a renewed Sleeper league's goals to its new number", async () => {
  const kept = new Map([["sleeper:1", { season: 2026, goals: [{ id: "added", text: "x" }] }]]);
  await moveGoals({ fetch: server(kept), serverUrl: "", token: "t" }, "sleeper:1", "sleeper:2");
  expect(kept.get("sleeper:2")?.goals).toHaveLength(1);
  expect(kept.get("sleeper:1")?.goals).toEqual([]);
});

import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WinChancesOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { loadEntries, saveEntries, SURVIVOR_KEY, toggle } from "../src/survivor/keep";
import { loadChances } from "../src/survivor/load";
import {
  assign,
  bestChoices,
  bestPlan,
  fillPlan,
  nextGood,
  throughChance,
  type Chances,
} from "../src/survivor/plan";
import { SurvivorApp } from "../src/survivor/SurvivorApp";
import { cellLabel, nextWords } from "../src/survivor/words";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const chancesFrom = (table: Record<string, Record<number, number>>): Chances =>
  new Map(
    Object.entries(table).map(([team, weeks]) => [
      team,
      new Map(Object.entries(weeks).map(([week, chance]) => [Number(week), chance])),
    ]),
  );

/** Every way of giving each week a different club or nobody: the best of them. */
function tryAll(chances: Chances, weeks: readonly number[], used: Set<string>): [number, number] {
  const [week, ...rest] = weeks;
  if (week === undefined) return [0, 0];
  let best = tryAll(chances, rest, used);
  for (const [team, byWeek] of chances) {
    const chance = byWeek.get(week);
    if (chance === undefined || used.has(team)) continue;
    used.add(team);
    const [filled, value] = tryAll(chances, rest, used);
    used.delete(team);
    const found: [number, number] = [filled + 1, value + Math.log(chance)];
    if (found[0] > best[0] || (found[0] === best[0] && found[1] > best[1])) best = found;
  }
  return best;
}

/** The same numbers every run. */
function random(seed: number): () => number {
  let at = seed;
  return () => {
    at = (at * 48271) % 2147483647;
    return at / 2147483647;
  };
}

describe("the plan", () => {
  it("matches trying all, on 6 by 6 with byes", () => {
    for (let seed = 1; seed <= 25; seed += 1) {
      const next = random(seed);
      const table: Record<string, Record<number, number>> = {};
      for (const team of ["A", "B", "C", "D", "E", "F"]) {
        const weeks: Record<number, number> = {};
        for (let week = 13; week <= 18; week += 1) {
          if (next() > 0.2) weeks[week] = 0.05 + 0.9 * next();
        }
        table[team] = weeks;
      }
      const chances = chancesFrom(table);
      const weeks = [13, 14, 15, 16, 17, 18];
      const plan = bestPlan(chances, weeks, new Set());
      const value = [...plan].reduce(
        (sum, [week, team]) => sum + Math.log(table[team]?.[week] ?? 0),
        0,
      );
      const [filled, best] = tryAll(chances, weeks, new Set());
      expect(plan.size).toBe(filled);
      expect(value).toBeCloseTo(best, 9);
      expect(new Set(plan.values()).size).toBe(plan.size);
    }
  });

  it("assigns the cheapest column to each row", () => {
    expect(
      assign([
        [1, 2],
        [1, 3],
      ]),
    ).toEqual([1, 0]);
  });

  it("leaves weeks empty when there are more weeks than clubs", () => {
    const chances = chancesFrom({ A: { 17: 0.6, 18: 0.9 } });
    expect([...bestPlan(chances, [17, 18], new Set())]).toEqual([[18, "A"]]);
    expect(bestPlan(chances, [18], new Set(["A"])).size).toBe(0);
    expect(bestPlan(chances, [], new Set()).size).toBe(0);
  });

  it("keeps your picks and fills the rest", () => {
    const chances = chancesFrom({ A: { 17: 0.9, 18: 0.8 }, B: { 17: 0.7, 18: 0.6 } });
    expect(fillPlan(chances, new Map([[18, "A"]]), 17)).toEqual(
      new Map([
        [18, "A"],
        [17, "B"],
      ]),
    );
  });

  it("saves the best club for later when that is worth more", () => {
    const chances = chancesFrom({ A: { 17: 0.8, 18: 0.9 }, B: { 17: 0.75, 18: 0.2 } });
    const [first] = bestChoices(chances, new Map(), 17);
    expect(first).toEqual({ team: "B", chance: 0.75, nextGood: null });
  });

  it("leaves out clubs used before the week, and a club with no weeks left", () => {
    const chances = chancesFrom({ A: { 17: 0.8 }, B: { 17: 0.7 }, C: { 3: 0.9 } });
    const teams = bestChoices(chances, new Map([[16, "A"]]), 17).map((c) => c.team);
    expect(teams).toEqual(["B"]);
  });

  it("finds the next good week and the chance of getting through", () => {
    const chances = chancesFrom({ A: { 3: 0.9, 4: 0.5, 5: 0.7 }, B: { 4: 0.5 } });
    expect(nextGood(chances, "A", 3)).toBe(5);
    expect(nextGood(chances, "B", 3)).toBeNull();
    const picks = new Map([
      [3, "A"],
      [4, "B"],
    ]);
    expect(throughChance(chances, picks, 3)).toBeCloseTo(0.45);
    expect(throughChance(chances, picks, 5)).toBeNull();
  });
});

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

describe("what is kept", () => {
  it("keeps entries for the season only", () => {
    const storage = memory();
    saveEntries(storage, 2026, [new Map([[2, "KC"]]), new Map()]);
    expect(loadEntries(storage, 2026)).toEqual([new Map([[2, "KC"]]), new Map()]);
    expect(loadEntries(storage, 2027)).toEqual([new Map()]);
    storage.setItem(SURVIVOR_KEY, "not json");
    expect(loadEntries(storage, 2026)).toEqual([new Map()]);
  });

  it("uses a club once and takes it back on a second tap", () => {
    const one = toggle(new Map(), 3, "KC");
    expect(toggle(one, 4, "KC")).toEqual(new Map([[4, "KC"]]));
    expect(toggle(one, 3, "KC").size).toBe(0);
    expect(toggle(one, 3, "BUF")).toEqual(new Map([[3, "BUF"]]));
  });
});

const cell = (week: number, opponent: string, chance: number) => ({
  week,
  opponent,
  home: true,
  neutral: false,
  chance,
  lined: true,
  won: null,
});

const DATA: WinChancesOut = {
  season: 2026,
  status: "open",
  week: 17,
  clubs: [
    { team: "BUF", weeks: [cell(17, "MIA", 0.8), cell(18, "NE", 0.6)] },
    { team: "KC", weeks: [cell(17, "DEN", 0.7)] },
  ],
};

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function show(answer: unknown, status = 200) {
  const storage = memory();
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  const fetch: LeagueFetch = () => Promise.resolve(json(answer, status));
  render(<SurvivorApp serverUrl="https://otc.example" storage={storage} fetch={fetch} />);
  return storage;
}

describe("the page", () => {
  it("lists each club of the week by logo and name", async () => {
    show(DATA);
    await screen.findByRole("heading", { name: "This week: week 17" });
    const list = screen.getByRole("list");
    expect(within(list).getByText(/Bills/)).toBeTruthy();
    expect(within(list).getByText(/Chiefs/)).toBeTruthy();
    expect(list.querySelector('img[src*="teamlogos/nfl/500/buf"]')).toBeTruthy();
  });

  it("shows this week's choices and marks a pick", async () => {
    const storage = show(DATA);
    await screen.findByRole("heading", { name: "This week: week 17" });
    const table = screen.getByRole("table");
    fireEvent.click(within(table).getByRole("button", { name: /^BUF week 17/ }));
    expect(within(table).getByRole("button", { name: /^BUF week 18.*used/ })).toBeTruthy();
    expect(loadEntries(storage, 2026)[0]).toEqual(new Map([[17, "BUF"]]));
    expect(screen.getByRole("status").textContent).toContain("80%");
    fireEvent.click(screen.getByRole("button", { name: "Clear used" }));
    expect(loadEntries(storage, 2026)[0]?.size).toBe(0);
  });

  it("plans the weeks left and holds more than one entry", async () => {
    const storage = show(DATA);
    fireEvent.click(await screen.findByRole("button", { name: "Plan it for me" }));
    expect(loadEntries(storage, 2026)[0]?.size).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Add an entry" }));
    expect(screen.getByRole("button", { name: "Entry 2" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(loadEntries(storage, 2026)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Remove this one" }));
    expect(loadEntries(storage, 2026)).toHaveLength(1);
  });

  it("shows past weeks when asked", async () => {
    show(DATA);
    await screen.findByRole("table");
    expect(screen.queryByRole("columnheader", { name: "Wk 1" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Past weeks" }));
    expect(screen.getByRole("columnheader", { name: "Wk 1" })).toBeTruthy();
  });

  it("says when it opens, and when the season is over offers no plan", async () => {
    show({ ...DATA, status: "waiting", clubs: [] });
    await screen.findByText(/This opens with the 2026 schedule in May/);
    cleanup();
    show({ ...DATA, status: "over" });
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Plan it for me" })).toBeNull();
    expect(
      screen.getByText("This season is over. The next one opens with the 2027 schedule in May."),
    ).toBeTruthy();
  });

  it("offers to try again", async () => {
    show({ detail: "no" }, 503);
    expect(await screen.findByRole("button", { name: /Try again/i })).toBeTruthy();
  });

  it("refuses an answer of another shape", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(json({}));
    expect((await loadChances(fetch, "https://x", "key")).kind).toBe("problem");
  });
});

describe("the words", () => {
  it("says a cell and the next good week", () => {
    expect(cellLabel("BUF", cell(17, "MIA", 0.8), "picked")).toBe(
      "BUF week 17, at home to MIA, 80%, your pick",
    );
    expect(cellLabel("KC", { ...cell(2, "LV", 0.4), home: false, won: false }, null)).toBe(
      "KC week 2, at LV, 40%, didn't win",
    );
    expect(nextWords(9)).toBe("its next good week is week 9");
    expect(nextWords(null)).toBe("no later week at 70% or better");
  });
});

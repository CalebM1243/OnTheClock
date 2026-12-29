// Draw your league's draft order (issue #2068).
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { below, draw, firstOdds, labelled, parseList, type Source } from "../src/order/draw";
import { countDraw, loadKept, PAGE_KEY } from "../src/order/keep";
import { OrderApp } from "../src/order/OrderApp";
import { STEP_MS } from "../src/order/Reveal";
import { orderText } from "../src/order/words";
import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";

/** A repeatable stream of 32-bit numbers. */
function seeded(seed = 1): Source {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return (t ^ (t >>> 14)) >>> 0;
  };
}

const listed =
  (...numbers: number[]): Source =>
  () =>
    numbers.shift() ?? 0;

function memory() {
  const map = new Map<string, string>();
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

describe("the draw", () => {
  it("draws again past the last whole multiple, so no team is favoured", () => {
    // 2^32 = 4 mod 6: the last four numbers are drawn again.
    expect(below(6, listed(4294967292, 4294967295, 8))).toBe(2);
    expect(below(6, listed(4294967291))).toBe(5);
  });

  it("can give every order", () => {
    const source = seeded();
    const seen = new Set<string>();
    for (let i = 0; i < 2000; i += 1) seen.add(draw([1, 1, 1, 1], source).join(""));
    expect(seen.size).toBe(24);
    const weighted = new Set<string>();
    for (let i = 0; i < 2000; i += 1) weighted.add(draw([3, 2, 1, 1], source).join(""));
    expect(weighted.size).toBe(24);
  });

  it.each([[[1, 1, 1, 1, 1]], [[5, 3, 1, 1, 0]], [[0, 0, 0, 0]]])(
    "gives the first pick as often as it says (%j)",
    (balls) => {
      const source = seeded(7);
      const first = balls.map(() => 0);
      for (let i = 0; i < 100_000; i += 1) first[draw(balls, source)[0]!]! += 1;
      firstOdds(balls).forEach((odds, i) => {
        expect(Math.abs(first[i]! / 100_000 - odds)).toBeLessThan(0.01);
      });
    },
  );

  it("draws teams without balls after all who have some", () => {
    const source = seeded(3);
    for (let i = 0; i < 200; i += 1) {
      expect(draw([0, 1, 0, 1], source).slice(0, 2).sort()).toEqual([1, 3]);
    }
  });

  it("reads a pasted list", () => {
    expect(parseList("1. Aces\r\n2) Bears\n\n- Cats\n• Dogs, Eels,\n#6: Foxes\n  \n49ers")).toEqual(
      ["Aces", "Bears", "Cats", "Dogs", "Eels", "Foxes", "49ers"],
    );
    expect(parseList("A\u202eB\u200f")).toEqual(["AB"]);
    expect(parseList("")).toEqual([]);
  });

  it("numbers teams with the same name", () => {
    expect(labelled(["A", "B", "A"])).toEqual(["A (1)", "B", "A (2)"]);
  });

  it("counts draws of the same names, in any order, and not of others", () => {
    const store = memory();
    expect(countDraw(store, ["A", "B"])).toBe(1);
    expect(countDraw(store, ["b", "a"])).toBe(2);
    expect(countDraw(store, ["A", "C"])).toBe(1);
    expect(countDraw(store, ["A", "B"])).toBe(3);
  });
});

const NAMES = ["Aces", "Bears", "Cats", "Dogs"];

describe("the page", () => {
  const fetch = vi.fn();
  let store = memory();

  beforeEach(() => {
    forgetAccountProbe();
    skipAccountWait();
    store = memory();
    fetch.mockReset();
    vi.stubGlobal("fetch", fetch);
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  const open = () =>
    render(
      <OrderApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        source={seeded()}
        now={() => Date.UTC(2027, 7, 20, 1, 5)}
      />,
    );

  const type = (names: readonly string[]): void => {
    names.forEach((name, i) =>
      fireEvent.input(screen.getByRole("textbox", { name: `Team ${i + 1}` }), {
        target: { value: name },
      }),
    );
  };
  const paste = (text: string): void => {
    fireEvent.input(screen.getByRole("textbox", { name: /One team a line/ }), {
      target: { value: text },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this list" }));
  };
  const drawButton = () => screen.getByRole("button", { name: "Draw the order" });
  const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  const said = () => screen.getByRole("status").textContent;
  const drawn = () => loadKept(store).drawn!;
  /** What was asked of the server's API (the header's sign-in check is not of it). */
  const asked = () =>
    fetch.mock.calls.map(([url]) => String(url)).filter((u) => u.includes("/api/"));

  it.each([
    [3, "Name at least 4 teams."],
    [33, "32 teams at most. Take 1 out."],
  ])("won't draw %d teams", (count, why) => {
    open();
    paste(Array.from({ length: count }, (_, i) => `Team ${i}`).join("\n"));
    expect(screen.getByText(why)).toBeTruthy();
    fireEvent.click(drawButton());
    expect(drawn()).toBeNull();
  });

  it.each([4, 32])("draws %d teams", (count) => {
    open();
    paste(Array.from({ length: count }, (_, i) => `Club ${i}`).join(","));
    fireEvent.click(drawButton());
    expect(new Set(drawn().names).size).toBe(count);
  });

  it("shows the last pick first, one at a time, each said once", () => {
    open();
    type(NAMES);
    fireEvent.click(drawButton());
    const order = drawn().names;
    expect(said()).toBe("");
    press("Next");
    expect(said()).toBe(`Pick 4: ${order[3]}`);
    press("Next");
    expect(said()).toBe(`Pick 3: ${order[2]}`);
    press("Show all");
    expect(said()).toBe(`Pick 1: ${order[0]}. Pick 2: ${order[1]}`);
    const rows = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual(order.map((n, i) => `${i + 1}${n}`));
    expect(drawn().names).toEqual(order);
    expect(asked()).toEqual([]);
  });

  it("goes by itself every two seconds", async () => {
    vi.useFakeTimers();
    open();
    type(NAMES);
    fireEvent.click(drawButton());
    press("Every 2 seconds");
    for (let shown = 1; shown <= 4; shown += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(STEP_MS);
      });
      expect(drawn().shown).toBe(shown);
    }
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
  });

  it("keeps the same order through a reload, and says nothing again", () => {
    open();
    type(NAMES);
    fireEvent.click(drawButton());
    press("Next");
    const before = drawn();
    cleanup();
    open();
    expect(drawn()).toEqual(before);
    expect(said()).toBe("");
    expect(screen.getByText(before.names[3]!, { selector: "li span" })).toBeTruthy();
    expect(screen.queryByText(before.names[0]!)).toBeNull();
  });

  it("counts every draw, through a change of teams and a reload", () => {
    open();
    type(NAMES);
    fireEvent.click(drawButton());
    expect(screen.getByText("Drawn once")).toBeTruthy();
    press("Draw again");
    press("Change teams");
    cleanup();
    open();
    fireEvent.click(drawButton());
    expect(screen.getByText("Drawn 3 times")).toBeTruthy();
  });

  it("shows each team's chance of the first pick as the balls change", () => {
    open();
    type(NAMES);
    press("More chance for some");
    expect(screen.getAllByText("25% for pick 1")).toHaveLength(4);
    fireEvent.change(screen.getByRole("spinbutton", { name: "Balls for team 1" }), {
      target: { value: "7" },
    });
    expect(screen.getByText("70% for pick 1")).toBeTruthy();
    fireEvent.click(drawButton());
    press("Show all");
    const text = orderText(drawn());
    expect(text).toContain("Aces (7 balls)");
    expect(text).toContain("More chance for some. Drawn once.");
    expect(text).toContain("2027");
  });

  it("keeps the names in the browser only", () => {
    open();
    type(NAMES);
    expect(store.getItem(PAGE_KEY)).toContain("Bears");
    expect(location.href).not.toContain("Bears");
    expect(screen.queryByRole("button", { name: "Fill in from my league" })).toBeNull();
    expect(asked()).toEqual([]);
  });

  it.each([
    [
      "sleeper",
      {
        teams: [
          { name: "Aces", roster: 1 },
          { name: null, roster: 2 },
        ],
      },
      "teams",
    ],
    ["espn", { teams: [{ label: "Aces" }, { label: "Team 2" }] }, "trade-league?rosters=true"],
  ])("fills in from a chosen %s league when signed in", async (kind, answer, page) => {
    store.setItem(
      "ontheclock.setup.v1",
      JSON.stringify({ source: { kind, id: "900000000000000001" } }),
    );
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k" }));
    fetch.mockImplementation((url: string) =>
      Promise.resolve({
        status: 200,
        ok: true,
        json: () => Promise.resolve(url.includes("/api/") ? answer : {}),
      }),
    );
    open();
    await act(async () => {
      press("Fill in from my league");
      await Promise.resolve();
    });
    expect(asked()[0]).toContain(`/api/v1/${kind}/leagues/900000000000000001/${page}`);
    await waitFor(() =>
      expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Team 2" }).value).toBe(
        "Team 2",
      ),
    );
  });

  it("names an ESPN league's teams before its season, from the league page's copy", async () => {
    store.setItem("ontheclock.setup.v1", JSON.stringify({ source: { kind: "espn", id: "4242" } }));
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k" }));
    const early = { detail: "Your season starts with week 1. This page opens then." };
    fetch.mockImplementation((url: string) =>
      Promise.resolve(
        url.includes("/trade-league")
          ? { status: 409, ok: false, json: () => Promise.resolve(early) }
          : {
              status: 200,
              ok: true,
              json: () =>
                Promise.resolve(
                  url.includes("/practice/")
                    ? [{ leagueId: "4242", teamNames: ["Aces", "Owls"] }]
                    : {},
                ),
            },
      ),
    );
    open();
    await act(async () => {
      press("Fill in from my league");
      await Promise.resolve();
    });
    await waitFor(() =>
      expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Team 2" }).value).toBe("Owls"),
    );
  });
});

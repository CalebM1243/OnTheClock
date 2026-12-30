// @vitest-environment happy-dom
/** "My claims" (issue #3123): the model, what is kept, and the sheet. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FreePlayerOut, WaiverAdvice } from "../src/core/api.gen";
import { ClaimsSheet } from "../src/league/ClaimsSheet";
import { keepClaims, keptClaims } from "../src/league/claims-keep";
import {
  changeLine,
  couldHappen,
  faults,
  faultText,
  moveLine,
  removeLine,
  results,
  stepWords,
  type ClaimFacts,
  type ClaimLine,
} from "../src/league/claims-model";
import { suggestedLines } from "../src/league/claims-start";
import { DropsLeague } from "../src/league/DropChoices";
import {
  AddClaim,
  ClaimsFrom,
  ClaimsWhose,
  loadClaimsSheet,
  MyClaims,
} from "../src/league/my-claims";
import type { Whose } from "../src/league/marked-done";

afterEach(cleanup);

const line = (id: string, more: Partial<ClaimLine> = {}): ClaimLine => ({
  id,
  name: `Player ${id}`,
  position: "RB",
  team: "KC",
  bid: 5,
  drop: null,
  after: null,
  ...more,
});
const drop = (id: string) => ({ id, name: `Mine ${id}` });
const facts = (more: Partial<ClaimFacts> = {}): ClaimFacts => ({
  budgetLeft: 61,
  roster: new Set(["m1", "m2", "m3"]),
  spots: 3,
  minBid: 0,
  ...more,
});
const kinds = (lines: ClaimLine[], of = facts()) =>
  [...faults(lines, of).values()].map((f) => f.map((x) => x.kind));

describe("what could happen", () => {
  it("counts one of a tied group, the dearest, in each of two groups", () => {
    const lines = [
      line("a", { bid: 14, drop: drop("m1") }),
      line("b", { bid: 9, drop: drop("m1"), after: "a" }),
      line("c", { bid: 3, drop: drop("m2") }),
      line("d", { bid: 8, drop: drop("m2"), after: "c" }),
    ];
    expect(couldHappen(lines, facts())).toEqual({ spend: 22, adds: 2, size: 3 });
  });

  it("lets two lines that wait on the same one both go through", () => {
    const lines = [
      line("a", { bid: 10, drop: drop("m1") }),
      line("b", { bid: 6, drop: drop("m2"), after: "a" }),
      line("c", { bid: 6, drop: drop("m3"), after: "a" }),
    ];
    expect(couldHappen(lines, facts()).spend).toBe(12);
  });

  it("adds no more than there is room for without a drop", () => {
    const lines = [line("a"), line("b"), line("c", { drop: drop("m1") })];
    expect(couldHappen(lines, facts({ spots: 4 }))).toEqual({ spend: 10, adds: 2, size: 4 });
    expect(couldHappen(lines, facts({ spots: null })).size).toBeNull();
  });
});

describe("faults", () => {
  it("says more money than is left, and a bid under the smallest", () => {
    const two = [
      line("a", { bid: 40, drop: drop("m1") }),
      line("b", { bid: 30, drop: drop("m2") }),
    ];
    expect(kinds(two)).toEqual([["money"], ["money"]]);
    expect(kinds([line("a", { bid: 0, drop: drop("m1") })], facts({ minBid: 1 }))).toEqual([
      ["low-bid"],
    ]);
  });

  it("says the same drop on untied lines, and nothing once they are tied", () => {
    const lines = [line("a", { drop: drop("m1") }), line("b", { drop: drop("m1") })];
    expect(kinds(lines)).toEqual([[], ["same-drop"]]);
    expect(kinds([...changeLine(lines, "b", { after: "a" })])).toEqual([[], []]);
    const second = faults(lines, facts()).get("b")?.[0];
    expect(second && faultText(second, "ESPN")).toContain("check the order on ESPN");
  });

  it("says a drop who has gone, and no room with nobody to drop", () => {
    expect(kinds([line("a", { drop: drop("zz") })])).toEqual([["drop-gone"]]);
    expect(kinds([line("a")])).toEqual([["no-room"]]);
    expect(kinds([line("a")], facts({ spots: null }))).toEqual([[]]);
  });
});

describe("order and ties", () => {
  const lines = [line("a"), line("b", { after: "a" }), line("c")];

  it("moves a line, and unties one that would point down", () => {
    const moved = moveLine(lines, "b", 0);
    expect(moved.lines.map((l) => [l.id, l.after])).toEqual([
      ["b", null],
      ["a", null],
      ["c", null],
    ]);
    expect(moved.untied).toEqual(["Player b"]);
    expect(moveLine(lines, "c", 0).untied).toEqual([]);
  });

  it("unties the lower line when the upper is removed, and says so", () => {
    const after = removeLine(lines, "a");
    expect(after.lines[0]).toMatchObject({ id: "b", after: null });
    expect(after.untied).toEqual(["Player b"]);
  });

  it("writes the step to type", () => {
    const two = [line("a", { drop: drop("m1") }), line("b", { bid: null, after: "a" })];
    expect(stepWords(two[0]!, two)).toBe("Claim Player a, drop Mine m1, bid $5");
    expect(stepWords(two[1]!, two)).toBe("Claim Player b (only if you don't get Player a)");
  });
});

describe("after waivers ran", () => {
  const lines = [line("a", { drop: drop("m1") }), line("b", { drop: drop("gone") })];

  it("goes by the page's claim results", () => {
    const out = results(lines, new Set(["m1"]), [{ playerId: "a", won: false }]);
    expect([out.get("a"), out.get("b")]).toEqual(["lost", "lost"]);
  });

  it("goes by the roster where there are none", () => {
    const out = results(lines, new Set(["a", "m1"]), null);
    expect([out.get("a"), out.get("b")]).toEqual(["won", null]);
  });
});

function store() {
  const kept = new Map<string, string>();
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
}
const whose = (storage = store(), who: string | null = "me"): Whose => ({
  storage,
  who,
  platform: "sleeper",
  leagueId: "L1",
});

describe("what is kept", () => {
  it("is one account's, for one week", () => {
    const storage = store();
    keepClaims(whose(storage), 9, { lines: [line("a")], typed: ["a"] });
    expect(keptClaims(whose(storage), 9)?.typed).toEqual(["a"]);
    expect(keptClaims(whose(storage, "someone else"), 9)).toBeNull();
    expect(keptClaims(whose(storage), 10)).toBeNull();
    keepClaims(whose(storage), 9, null);
    expect(keptClaims(whose(storage), 9)).toBeNull();
  });

  it("keeps nothing for someone not known", () => {
    const storage = store();
    keepClaims(whose(storage, null), 9, { lines: [line("a")], typed: [] });
    expect(keptClaims(whose(storage, null), 9)).toBeNull();
  });
});

const player = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "KC",
});
const move = (id: string, name: string, addable: string, bid: number) => ({
  add: player(id, name),
  drop: player("m1", "Old Hand"),
  addable,
  bid,
});
const ADVICE = {
  week: 9,
  budgetLeft: 61,
  roster: [player("m1", "Old Hand"), player("m2", "Spare Man")],
  moves: [move("1", "Warren", "claim", 14), move("2", "Free Man", "now", 0)],
} as unknown as WaiverAdvice;

describe("the sheet", () => {
  const open = (storage = store()) => {
    const fetch = vi.fn(() =>
      Promise.resolve({ status: 200, json: () => Promise.resolve([player("3", "Tracy")]) }),
    );
    render(
      <ClaimsSheet
        whose={whose(storage)}
        advice={ADVICE}
        owners={null}
        finder={{ serverUrl: "https://h.test", fetch, token: "t", onKeyProblem: () => {} }}
        spots={2}
        minBid={1}
        onClose={() => {}}
      />,
    );
    return storage;
  };

  it("starts from the suggested claims and leaves a free add out", () => {
    expect(suggestedLines(ADVICE).map((l) => l.name)).toEqual(["Warren"]);
    open();
    expect(screen.getByLabelText("Bid for Warren")).toHaveProperty("value", "14");
    expect(screen.getByText(/Most you could spend: \$14 of \$61/)).toBeTruthy();
    expect(screen.getByText(/Roster after that: 2 of 2/)).toBeTruthy();
  });

  it("takes a player from the search box, ties him, and keeps the list", async () => {
    const storage = open();
    fireEvent.input(screen.getByLabelText("Find a player"), { target: { value: "Tra" } });
    fireEvent.click(await screen.findByRole("button", { name: /Tracy/ }));
    const row = screen.getByLabelText("Bid for Tracy").closest("li") as HTMLElement;
    expect(within(row).getByText(/No room on your roster/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Who to drop for Tracy"), { target: { value: "m1" } });
    expect(screen.getByText(/Also drops Old Hand/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("When to claim Tracy"), { target: { value: "1" } });
    expect(screen.queryByText(/Also drops/)).toBeNull();
    expect(
      screen.getByText("Claim Tracy, drop Old Hand, bid $1 (only if you don't get Warren)"),
    ).toBeTruthy();
    await waitFor(() => expect(keptClaims(whose(storage), 9)?.lines).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: "Move Tracy up" }));
    expect(screen.getByText("No longer tied: Tracy.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear the list" }));
    expect(screen.getByText("No claims yet. Add a player to start your list.")).toBeTruthy();
    expect(keptClaims(whose(storage), 9)).toBeNull();
  });
});

describe("the button in the moves card", () => {
  const league = {
    fetch: vi.fn(() => Promise.resolve({ status: 200, json: () => Promise.resolve([]) })),
    serverUrl: "https://h.test",
    token: "t",
    platform: "sleeper" as const,
    leagueId: "L1",
    username: "me",
  };
  const button = (advice: object = ADVICE, mine: Whose | null = whose()) => (
    <ClaimsWhose.Provider value={mine}>
      <DropsLeague.Provider value={league}>
        <MyClaims advice={advice as WaiverAdvice} now={0} />
      </DropsLeague.Provider>
    </ClaimsWhose.Provider>
  );

  it("opens the sheet", async () => {
    render(button());
    fireEvent.click(screen.getByRole("button", { name: "My claims" }));
    await loadClaimsSheet();
    expect(await screen.findByRole("heading", { name: "My claims" })).toBeTruthy();
  });

  it.each([
    ["pickups are off", { ...ADVICE, addsOff: true }],
    ["the league is best ball", { ...ADVICE, bestBall: true }],
    ["the league is a guillotine one", { ...ADVICE, guillotine: {} }],
  ])("isn't there when %s", (_why, advice) => {
    render(button(advice));
    expect(screen.queryByRole("button", { name: "My claims" })).toBeNull();
  });

  it("isn't there for someone not known", () => {
    render(button(ADVICE, whose(store(), null)));
    expect(screen.queryByRole("button", { name: "My claims" })).toBeNull();
  });
});

describe("the free players' own button", () => {
  const free = (addable: string | null) =>
    ({
      player: player("7", "Stream"),
      drop: player("m2", "Spare Man"),
      addable,
    }) as unknown as FreePlayerOut;
  const row = (mine: Whose, addable: string | null = "claim", advice: object = ADVICE) => (
    <ClaimsWhose.Provider value={mine}>
      <ClaimsFrom.Provider value={advice as WaiverAdvice}>
        <AddClaim row={free(addable)} />
      </ClaimsFrom.Provider>
    </ClaimsWhose.Provider>
  );

  it("adds him after the suggested claims, with the drop his row names", () => {
    const mine = whose();
    render(row(mine));
    fireEvent.click(screen.getByRole("button", { name: /^Add to my claims.*Stream$/ }));
    expect(screen.getByRole("status").textContent).toBe("In My claims.");
    const lines = keptClaims(mine, 9)?.lines;
    expect(lines?.map((l) => [l.name, l.bid, l.drop?.name])).toEqual([
      ["Warren", 14, "Old Hand"],
      ["Stream", 0, "Spare Man"],
    ]);
  });

  it("says a full list is full", () => {
    const mine = whose();
    const lines = Array.from({ length: 12 }, (_, i) => line(String(100 + i)));
    keepClaims(mine, 9, { lines, typed: [] });
    render(row(mine));
    expect(screen.getByText("Your claim list is full.")).toBeTruthy();
  });

  it.each([
    ["he can be added now", "now", ADVICE],
    ["he can't be added", "no", ADVICE],
    ["pickups are off", "claim", { ...ADVICE, addsOff: true }],
  ])("isn't there when %s", (_why, addable, advice) => {
    const { container } = render(row(whose(), addable, advice));
    expect(container.textContent).toBe("");
  });
});

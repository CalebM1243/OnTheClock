import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftPick, DraftSnapshot } from "../src/core/api.gen";
import { justTaken, liveBoard } from "../src/dashboard/live-board";
import { LiveGrid } from "../src/dashboard/LiveGrid";
import { columnOf } from "../src/dashboard/pick-order";
import type { DraftState, DraftStore } from "../src/core/state";
import { LivePanel } from "../src/ui/LivePanel";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const manager = (slot: number) => ({
  platformId: `m${slot}`,
  displayName: null,
  teamName: `Team name ${slot}`,
  draftSlot: slot,
  userId: null,
  hasAccount: null,
  division: null,
});

function pick(pickNo: number, teams: number, over: Partial<DraftPick> = {}): DraftPick {
  const round = Math.ceil(pickNo / teams);
  const inRound = pickNo - (round - 1) * teams;
  const slot = round % 2 === 1 ? inRound : teams + 1 - inRound;
  return {
    pickNo,
    round,
    roundPick: inRound,
    draftSlot: slot,
    manager: manager(slot),
    player: {
      name: `Player Number${pickNo}`,
      position: "RB",
      playerKey: "sleeper:none",
      nflTeam: null,
    },
    isKeeper: false,
    auctionAmount: null,
    ...over,
  } as unknown as DraftPick;
}

function draft(
  picks: readonly DraftPick[],
  { teams = 12, rounds = 15, type = "snake", status = "drafting" } = {},
): DraftSnapshot {
  const slots = Array.from({ length: teams }, (_, i) => i + 1);
  return {
    status,
    picks,
    onTheClock: null,
    turns: [],
    context: {
      settings: { teams, rounds, draftType: type },
      managers: slots.map(manager),
      slotToManagerId: Object.fromEntries(slots.map((s) => [String(s), `m${s}`])),
    },
  } as unknown as DraftSnapshot;
}

const picks = (n: number, teams = 12) => Array.from({ length: n }, (_, i) => pick(i + 1, teams));

describe("the just taken line", () => {
  it("names the last three, newest first", () => {
    expect(justTaken(draft(picks(5)))).toBe(
      "Just taken: Player Number5 (RB) · Player Number4 (RB) · Player Number3 (RB)",
    );
  });

  it("is gone in an auction: its clock says the last sale", () => {
    const sold = [pick(1, 12, { auctionAmount: 41 })];
    expect(justTaken(draft(sold, { type: "auction" }))).toBeNull();
  });

  it("leaves out keepers, and an undone pick leaves the line", () => {
    const kept = pick(30, 12, { isKeeper: true });
    expect(justTaken(draft([...picks(2), kept]))).not.toContain("Number30");
    expect(justTaken(draft(picks(1)))).toBe("Just taken: Player Number1 (RB)");
  });

  it("is empty before the first pick and gone outside the draft", () => {
    expect(justTaken(draft([]))).toBe("");
    expect(justTaken(draft([], { status: "pre_draft" }))).toBeNull();
    expect(justTaken(draft(picks(3), { status: "complete" }))).toBeNull();
  });
});

const cells = () => [...document.querySelectorAll("tbody td")];
const filled = () => cells().filter((c) => c.textContent !== "");

describe("the live board", () => {
  it("draws a draft joined halfway, 32 teams and all", () => {
    render(<LiveGrid snapshot={draft(picks(40, 32), { teams: 32, rounds: 3 })} slot={2} />);
    expect(cells()).toHaveLength(96);
    expect(filled()).toHaveLength(40);
    expect(screen.getByRole("columnheader", { name: "Team name 32" })).toBeTruthy();
  });

  it("shows a traded pick in its column, marked for the team that made it", () => {
    const traded = pick(1, 12, { manager: manager(4) });
    render(<LiveGrid snapshot={draft([traded])} slot={4} />);
    const cell = filled()[0]!;
    expect(cell.textContent).toContain("to Team name 4");
    expect(cell.hasAttribute("data-mine")).toBe(true);
  });

  it("puts an auction's players in the order each team bought them, with the price", () => {
    const sold = [
      pick(1, 12, { auctionAmount: 41, manager: manager(3), draftSlot: 3 }),
      pick(2, 12, { auctionAmount: 7, manager: manager(3), draftSlot: 3 }),
    ];
    render(<LiveGrid snapshot={draft(sold, { type: "auction" })} slot={null} />);
    expect(filled().map((c) => c.textContent)).toEqual([
      expect.stringContaining("$41"),
      expect.stringContaining("$7"),
    ]);
  });

  it("loads when its tab is drawn", async () => {
    render(liveBoard(draft(picks(1)), 1).body("grid", () => undefined));
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
    fireEvent.scroll(screen.getByRole("region", { name: "Draft board" }));
  });
});

describe("where the draft is, and the person's next pick", () => {
  it("knows each pick's column, third-round reversal included", () => {
    const settings = draft([], { teams: 12 }).context.settings;
    const of = (n: number, reversalRound = 0) => columnOf(n, { ...settings, reversalRound });
    expect([of(1), of(13), of(25)]).toEqual([1, 12, 1]);
    expect([of(13, 3), of(25, 3), of(37, 3)]).toEqual([12, 12, 1]);
  });

  it("says picking on the clock and outlines only the next pick", () => {
    const made = draft(picks(2));
    const snapshot = {
      ...made,
      onTheClock: { pickNo: 3, round: 1, slot: 3, managerId: "m3" },
      turns: [{ managerId: "m5", nextPickNo: 5, picksBefore: 2 }],
    } as unknown as DraftSnapshot;
    render(<LiveGrid snapshot={snapshot} slot={5} />);
    expect(document.querySelector("td[data-now]")?.textContent).toBe("picking");
    expect(document.querySelectorAll("td[data-next]")).toHaveLength(1);
  });
});

describe("the faces on the board", () => {
  const at = (n: number, over: object, more: Partial<DraftPick> = {}) =>
    pick(n, 12, {
      platform: "sleeper",
      player: {
        name: `Player Number${n}`,
        position: "RB",
        platformId: "4046",
        playerKey: "sleeper:4046",
        nflTeam: "KC",
        ...over,
      },
      ...more,
    });
  const show = (...made: DraftPick[]) =>
    render(<LiveGrid snapshot={draft(made)} slot={1} />).container;
  const src = (cell: Element | undefined) =>
    cell?.querySelector("img")?.getAttribute("src") ?? null;

  it("shows his face, loaded only near the screen, from the site his id is from", () => {
    show(at(1, {}), at(2, { playerKey: "espn:15847" }), at(3, { playerKey: "yahoo:4046" }));
    const [sleeper, espn, yahoo] = filled();
    expect(src(yahoo)).toBeNull();
    expect(src(sleeper)).toBe("https://sleepercdn.com/content/nfl/players/thumb/4046.jpg");
    expect(src(espn)).toContain("espncdn.com");
    expect(src(espn)).toContain("/15847.png");
    expect(sleeper?.querySelector("img")?.getAttribute("loading")).toBe("lazy");
    // His name is read once: the picture is only decoration.
    expect(sleeper?.querySelector("img")?.getAttribute("alt")).toBe("");
  });

  it("shows a defense's logo, from its letters when the site names no team", () => {
    show(
      at(1, {
        name: "Houston Texans",
        position: "DEF",
        platformId: "HOU",
        playerKey: "sleeper:HOU",
        nflTeam: null,
      }),
    );
    expect(src(filled()[0])).toContain("/500/hou.png");
  });

  it("shows only the colored cell when there is no photo, or it never arrives", () => {
    show(at(1, {}), at(2, { playerKey: "sleeper:none" }));
    const [late, none] = filled();
    expect(none?.querySelector("img")).toBeNull();
    const face = late!.querySelector("img")!;
    expect(face.hidden).toBe(false);
    fireEvent.error(face);
    expect(face.hidden).toBe(true);
  });

  it("keeps the words of a kept player and of a traded pick beside the face", () => {
    show(at(1, {}, { isKeeper: true }), at(2, {}, { manager: manager(9) }));
    const [kept, traded] = filled();
    expect(kept?.textContent).toBe("P. Number1RB1.01");
    expect(traded?.textContent).toBe("P. Number2to Team name 9RB1.02");
    expect(src(traded)).not.toBeNull();
  });

  it("does not take a keeper of a later round for the latest pick", () => {
    const moved: Element[] = [];
    const proto = HTMLElement.prototype as { animate?: unknown };
    proto.animate = function (this: Element) {
      moved.push(this);
    };
    try {
      const kept = pick(90, 12, { isKeeper: true });
      const { rerender } = render(<LiveGrid snapshot={draft([...picks(3), kept])} slot={1} />);
      rerender(<LiveGrid snapshot={draft([...picks(4), kept])} slot={1} />);
      expect(moved.map((cell) => cell.textContent)).toEqual(["P. Number4RB1.04"]);
    } finally {
      delete proto.animate;
    }
  });

  it("lets only the latest pick settle into its cell, not a board that opens full", () => {
    const moved: Element[] = [];
    const proto = HTMLElement.prototype as { animate?: unknown };
    const had = proto.animate;
    proto.animate = function (this: Element) {
      moved.push(this);
    };
    try {
      const { rerender } = render(<LiveGrid snapshot={draft(picks(3))} slot={1} />);
      expect(moved).toEqual([]);
      rerender(<LiveGrid snapshot={draft(picks(6))} slot={1} />);
      expect(moved.map((cell) => cell.textContent)).toEqual(["P. Number6RB1.06"]);
      rerender(<LiveGrid snapshot={draft(picks(5))} slot={1} />); // an undone pick
      expect(moved).toHaveLength(1);
    } finally {
      if (had === undefined) delete proto.animate;
      else proto.animate = had;
    }
  });
});

describe("the board on the live draft page", () => {
  const show = (state: DraftState, slot: number | null = 7, page = true) => {
    const store = { state, subscribe: () => () => undefined } as unknown as DraftStore;
    const none = () => undefined;
    return render(
      <LivePanel
        store={store}
        slot={slot}
        onChooseSlot={none}
        onRetry={none}
        now={() => NOW}
        {...(page ? { board: liveBoard } : {})}
      />,
    );
  };
  const taken = () => document.querySelector<HTMLElement>(".otc-taken");

  it("has words before the first pick too: the strip in it is hidden from a screen reader", () => {
    show(demoState({ picksMade: 0 }));
    expect(taken()?.dataset.strip).toBe("");
    expect(taken()?.querySelector(".otc-taken-names")?.textContent).toBe("No picks yet");
  });

  it("opens from the line of the latest picks, on someone else's turn", async () => {
    show(demoState({ picksMade: 26 }));
    expect(taken()?.textContent).toMatch(/^Just taken: .+ · .+ · .+/);
    fireEvent.click(taken()!);
    expect(screen.getByRole("tab", { name: "Board" }).getAttribute("aria-selected")).toBe("true");
    // On the picks since the person's own (tests/since.test.tsx); the grid is beside it.
    fireEvent.click(screen.getByRole("radio", { name: "Whole board" }));
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
    expect(document.querySelectorAll("tbody td[data-pos]")).toHaveLength(26);
  });

  it("leaves the room to the advice on the person's own turn", () => {
    show(demoState());
    expect(screen.getByText("You're on the clock")).toBeTruthy();
    expect(taken()).toBeNull();
    expect(screen.getByRole("tab", { name: "Board" })).toBeTruthy();
  });

  it("can be read before the person says which team is theirs", async () => {
    show(demoState({ picksMade: 26 }), null);
    fireEvent.click(screen.getByRole("tab", { name: "Board" }));
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Advice" }));
    expect(screen.getByText("Which team is yours?")).toBeTruthy();
  });

  it("is there in an auction too", () => {
    show(auctionState());
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Advice",
      "Opponents",
      "Board",
    ]);
  });

  it("stays off a page without one, such as the draft room's panel", () => {
    show(demoState({ picksMade: 26 }), 7, false);
    expect(screen.queryByRole("tab", { name: "Board" })).toBeNull();
    expect(taken()).toBeNull();
  });
});

describe("what stands under the advice", () => {
  it("is in the panel on the advice tab, and on no other", () => {
    const state = demoState();
    const store = { state, subscribe: () => () => undefined } as unknown as DraftStore;
    const under = () => <p>My own plan</p>;
    render(
      <LivePanel
        store={store}
        slot={1}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
        now={() => NOW}
        board={liveBoard}
        underAdvice={under}
      />,
    );
    expect(screen.getByText("My own plan").closest(".otc-main")).not.toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Board" }));
    expect(screen.queryByText("My own plan")).toBeNull();
  });
});

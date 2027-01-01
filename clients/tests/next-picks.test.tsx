/** Whom the person would probably get next, on the best-pick card (#3229). */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NextPicks as Sent } from "../src/core/api.gen";
import { parseMessage, type ChannelMessage } from "../src/core/messages";
import { reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { NextPicks } from "../src/dashboard/NextPicks";
import { demoMessages } from "../src/demo/scenario";
import { DraftPlayers } from "../src/player/draft-players";
import { NextPicksSlot } from "../src/ui/next-picks-slot";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const showWho = () => fireEvent.click(screen.getByRole("button", { name: "Show who" }));

type Place = Sent["turns"][number]["position"];

const turn = (pickNo: number, position: Place, ...names: [string, number][]) => ({
  pickNo,
  position,
  runs: 100,
  times: names.reduce((sum, [, times]) => sum + times, 0),
  players: names.map(([name, times]) => ({
    playerId: `sleeper:9${times}`,
    name,
    times,
    nflTeam: null,
  })),
});

const LEADS: Sent["turns"][] = [
  [turn(42, "TE", ["Harold Fannin", 55], ["Sam LaPorta", 31]), turn(55, "WR", ["Jayden Reed", 38])],
  [turn(42, "TE", ["Harold Fannin", 49]), turn(55, "RB", ["Rhamondre Stevenson", 34])],
  [turn(42, "WR", ["Mike Evans", 44]), turn(55, "RB", ["Rhamondre Stevenson", 33])],
];

/** The person's turn with the first options' gaps, and whom each leads to. */
function board(
  gaps: number[],
  leads: (Sent["turns"] | null)[],
  change = (_: any) => {},
): DraftState {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as any;
  const advice = message.advice.advice;
  advice.orderedBy = "planner";
  message.advice.onTheClock = true;
  gaps.forEach((gap, i) => (advice.options[i].behindBest = gap));
  advice.nextPicks = leads.flatMap((turns, i) =>
    turns === null ? [] : [{ playerId: advice.options[i].playerId, turns }],
  );
  change(message);
  return reduce(demoState({ picksMade: 30 }), {
    kind: "message",
    message: message as Extract<ChannelMessage, { type: "advice" }>,
  });
}

const nextOf = (state: DraftState) => buildView(state, 7, NOW).advice.next;

function show(state: DraftState, slot: typeof NextPicks | null = NextPicks) {
  return render(
    <NextPicksSlot.Provider value={slot}>
      <Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} waitCosts />
    </NextPicksSlot.Provider>,
  );
}

const phone = () =>
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(max-width: 600px)",
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }));

describe("what the view says", () => {
  it("is a row for each level player, the best first, and not for one further behind", () => {
    const next = nextOf(board([0, 2, 9], LEADS))!;
    expect(next.rows.map((row) => row.turns.map((t) => [t.label, t.position]))).toEqual([
      [
        ["4.06", "TE"],
        ["5.07", "WR"],
      ],
      [
        ["4.06", "TE"],
        ["5.07", "RB"],
      ],
    ]);
    expect(next.says).toEqual(["Either way, probably a tight end next."]);
  });

  it("says the same next position once, only when every one leads to it", () => {
    expect(nextOf(board([0, 1, 2], LEADS))!.says).toEqual([
      expect.stringMatching(/^\S+ or \S+: then a tight end\.$/),
      expect.stringMatching(/^\S+: then a wide receiver\.$/),
    ]);
    const all = [LEADS[0]!, LEADS[1]!, LEADS[0]!];
    expect(nextOf(board([0, 1, 2], all))!.says).toEqual([
      "Whoever you take, probably a tight end next.",
    ]);
    expect(nextOf(board([0, 20, 30], LEADS))!.says).toEqual([
      expect.stringMatching(/: then a tight end\.$/),
    ]);
  });

  it("is left out without a final whole-draft answer, and from an older server", () => {
    expect(nextOf(board([0, 1], LEADS, (m) => (m.planPending = true)))).toBeUndefined();
    expect(nextOf(board([0, 1], LEADS, (m) => (m.advice.onTheClock = false)))).toBeUndefined();
    expect(nextOf(board([0, 1], LEADS, (m) => (m.advice.engineVersion -= 1)))).toBeUndefined();
    expect(nextOf(board([0, 1], []))).toBeUndefined();
    expect(nextOf(board([0, 1], LEADS, (m) => delete m.advice.advice.nextPicks))).toBeUndefined();
  });
});

describe("the message", () => {
  const read = (change: (advice: any) => void) => {
    const message = structuredClone(
      demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
    ) as any;
    message.advice.advice.nextPicks = [{ playerId: "sleeper:1", turns: structuredClone(LEADS[0]) }];
    change(message.advice.advice);
    return parseMessage(JSON.stringify(message)).ok;
  };

  it("is read with it and without it, and refused when it is broken", () => {
    expect(read(() => {})).toBe(true);
    expect(read((advice) => delete advice.nextPicks)).toBe(true);
    expect(read((advice) => (advice.nextPicks[0].turns = null))).toBe(false);
    expect(read((advice) => delete advice.nextPicks[0].turns[0].players[0].name)).toBe(false);
  });
});

describe("the card", () => {
  it.each([1, 2, 3])("compares %i players in a table", (count) => {
    const gaps = [0, 20, 30].map((gap, i) => (i < count ? i : gap));
    show(board(gaps, LEADS));
    showWho();
    const table = screen.getByRole("table", { name: "Who you'd probably get next" });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["If you take", "At 4.06", "At 5.07"]);
    expect(within(table).getAllByRole("rowheader")).toHaveLength(count);
    const cells = within(table).getAllByRole("cell");
    expect(cells).toHaveLength(2 * count);
    expect(cells[0]!.textContent).toBe("TEFannin55orLaPorta31");
    expect(screen.getByText(/in 100 tries of the rest of the draft/)).toBeTruthy();
  });

  it("gives players who lead to the same picks one row", () => {
    show(board([0, 1, 2], [LEADS[0]!, LEADS[1]!, LEADS[0]!]));
    showWho();
    const table = within(screen.getByRole("table", { name: /get next/ }));
    const heads = table.getAllByRole("rowheader").map((head) => head.textContent);
    expect(heads).toHaveLength(2);
    expect(heads[0]).toMatch(/ or /);
  });

  it("shows one turn at the end of the draft, and a gap where one leads nowhere", () => {
    show(board([0, 1, 30], [[LEADS[0]![0]!], LEADS[1]!]));
    showWho();
    const table = within(screen.getByRole("table", { name: /get next/ }));
    expect(table.getAllByRole("columnheader")).toHaveLength(3);
    expect(table.getAllByRole("cell").map((cell) => cell.textContent !== "")).toEqual([
      true,
      false,
      true,
      true,
    ]);
  });

  it("opens a player from his name", () => {
    render(
      <DraftPlayers place="rail">
        <NextPicks next={nextOf(board([0, 1], LEADS))!} />
      </DraftPlayers>,
    );
    showWho();
    const name = screen.getByRole("button", { name: "LaPorta" });
    expect(name.getAttribute("aria-haspopup")).toBe("dialog");
    expect(name.getAttribute("data-player")).toBe("sleeper:931");
  });

  it("waits behind Why on a phone for a clear best pick, not in a toss-up", () => {
    phone();
    show(board([0, 20, 30], LEADS));
    expect(screen.queryByRole("button", { name: "Show who" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Why" }));
    expect(screen.getByRole("button", { name: "Show who" })).toBeTruthy();
    cleanup();
    show(board([0, 1, 30], LEADS));
    expect(screen.getByRole("button", { name: "Show who" })).toBeTruthy();
  });

  it("leaves no room without a plan, or in a draft room's own panel", () => {
    show(board([0, 1], []));
    expect(document.querySelector(".otd-next")).toBeNull();
    cleanup();
    show(board([0, 1], LEADS), null);
    expect(document.querySelector(".otd-next")).toBeNull();
  });
});

/** Two picks in a row, 4.06 (the person's) and the one after: each player is followed by
 * another of them. */
function backToBack(count: number, later = true): DraftState {
  const state = board(
    [0, 1, 2].map((gap, i) => (i < count ? gap : 30)),
    [],
  );
  const served = state.advice!.advice;
  const ids = served.advice.options.slice(0, count).map((option) => option.playerId);
  const pick = served.pickNo!;
  const nextPicks = ids.map((playerId, i) => ({
    playerId,
    turns: [
      {
        ...turn(pick + 1, "RB", ["Josh Judkins", 100]),
        players: [
          { playerId: ids[(i + 1) % count]!, name: "Other Man", times: 100, nflTeam: null },
        ],
      },
      ...(later ? [turn(pick + 20, "WR", ["Jayden Reed", 38])] : []),
    ],
  }));
  return board(
    [0, 1, 2].map((gap, i) => (i < count ? gap : 30)),
    [],
    (m) => {
      m.advice.advice.nextPicks = nextPicks;
    },
  );
}

const PAIR = "You pick again right after: you can have two of them.";

describe("two picks in a row", () => {
  it.each([2, 3])("says once that %i level players give you two of them", (count) => {
    const next = nextOf(backToBack(count))!;
    expect(next.says).toEqual([PAIR]);
    expect(next.rows.map((row) => row.turns.length)).toEqual(Array(count).fill(1));
  });

  it("keeps only the later turn in the table", () => {
    show(backToBack(2));
    expect(screen.getByText(PAIR)).toBeTruthy();
    showWho();
    const table = within(screen.getByRole("table", { name: /get next/ }));
    expect(table.getAllByRole("columnheader")).toHaveLength(2);
    expect(table.getAllByRole("rowheader")).toHaveLength(1);
  });

  it("is the sentence alone when no later turn is left", () => {
    show(backToBack(2, false));
    expect(screen.getByText(PAIR)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show who" })).toBeNull();
  });
});

describe("the fold", () => {
  const expanded = () =>
    screen.getByRole("button", { name: /^(Show who|Hide)$/ }).getAttribute("aria-expanded");

  it("starts closed and, once opened, stays open for this draft", () => {
    show(board([0, 1], LEADS));
    expect(expanded()).toBe("false");
    expect(screen.queryByRole("table", { name: /get next/ })).toBeNull();
    showWho();
    expect(expanded()).toBe("true");
    cleanup();
    show(board([0, 1], LEADS));
    expect(expanded()).toBe("true");
    cleanup();
    show(board([0, 1], LEADS, (m) => (m.advice.draftId = "another")));
    expect(expanded()).toBe("false");
  });

  it("closes again, and stays closed", () => {
    show(board([0, 1], LEADS));
    showWho();
    fireEvent.click(screen.getByRole("button", { name: "Hide" }));
    cleanup();
    show(board([0, 1], LEADS));
    expect(expanded()).toBe("false");
  });
});

describe("other options under a toss-up", () => {
  /** Which option, counted from 1, each row is: the rows carry names and no rank. */
  const listed = (names: readonly string[]) =>
    [...document.querySelectorAll('.otc-table[aria-label="Other options"] .otc-row')].map(
      (row) => names.findIndex((name) => row.textContent?.includes(name)) + 1,
    );

  it.each([
    [2, 3],
    [3, 4],
    [6, 4],
  ])("with %i level, starts at rank %i", (count, first) => {
    const gaps = Array.from({ length: 7 }, (_, i) => (i < count ? i : 30 + i));
    let names: string[] = [];
    show(board(gaps, LEADS, (m) => (names = m.advice.advice.options.map((o: any) => o.name))));
    expect(listed(names)[0]).toBe(first);
  });
});

describe("the position that falls off most", () => {
  const falling = () =>
    board([0, 20, 30], LEADS, (m) => {
      m.advice.waiting = [
        { position: "RB", now: 251, later: 211, have: 0, spots: 2, full: false },
        { position: "QB", now: 300, later: 295, have: 0, spots: 1, full: false },
      ];
    });
  const line = () => screen.queryByText(/falls off most by your next turn/);

  it("is on the card on a wider screen", () => {
    show(falling());
    expect(line()).toBeTruthy();
  });

  it("waits behind Why on a phone, with the other reasons", () => {
    phone();
    show(falling());
    expect(line()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Why" }));
    expect(line()).toBeTruthy();
  });
});

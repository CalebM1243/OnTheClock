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
});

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
      <Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />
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
    expect(next.same).toBe("Either way, probably a tight end next.");
  });

  it("says the same next position once, only when every one leads to it", () => {
    expect(nextOf(board([0, 1, 2], LEADS))!.same).toBeNull();
    const all = [LEADS[0]!, LEADS[1]!, LEADS[0]!];
    expect(nextOf(board([0, 1, 2], all))!.same).toBe(
      "Whoever you take, probably a tight end next.",
    );
    expect(nextOf(board([0, 20, 30], LEADS))!.same).toBeNull();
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
    const table = within(screen.getByRole("table", { name: /get next/ }));
    const heads = table.getAllByRole("rowheader").map((head) => head.textContent);
    expect(heads).toHaveLength(2);
    expect(heads[0]).toMatch(/ or /);
  });

  it("shows one turn at the end of the draft, and a gap where one leads nowhere", () => {
    show(board([0, 1, 30], [[LEADS[0]![0]!], LEADS[1]!]));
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
    const name = screen.getByRole("button", { name: "LaPorta" });
    expect(name.getAttribute("aria-haspopup")).toBe("dialog");
    expect(name.getAttribute("data-player")).toBe("sleeper:931");
  });

  it("waits behind Why on a phone for a clear best pick, not in a toss-up", () => {
    phone();
    show(board([0, 20, 30], LEADS));
    expect(screen.queryByRole("table", { name: /get next/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Why" }));
    expect(screen.getByRole("table", { name: /get next/ })).toBeTruthy();
    cleanup();
    show(board([0, 1, 30], LEADS));
    expect(screen.getByRole("table", { name: /get next/ })).toBeTruthy();
  });

  it("leaves no room without a plan, or in a draft room's own panel", () => {
    show(board([0, 1], []));
    expect(document.querySelector(".otd-next")).toBeNull();
    cleanup();
    show(board([0, 1], LEADS), null);
    expect(document.querySelector(".otd-next")).toBeNull();
  });
});

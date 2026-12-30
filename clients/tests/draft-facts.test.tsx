// @vitest-environment happy-dom
/** The player view in a draft (issue #3150): what is shown with each fact missing, taking him
 * in practice, copying his name in a live draft, and a player taken while the view is open. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PanelView } from "../src/core/view";
import { DraftFacts, draftFacts } from "../src/player/DraftFacts";
import { DraftNowContext, makeNowStore, type DraftNow } from "../src/player/draft-now";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BYES = { season: "2027", byes: { KC: 10, BUF: 7, DET: 10 } };
const player = { playerId: "sleeper:9", name: "Milo Underhill", team: "KC", position: "RB" };

const mine = (name: string, nflTeam: string) => ({ name, nflTeam, position: "RB" });

function view(taken: readonly string[] = []): PanelView {
  return {
    advice: { oddsLabel: "There at 4.06" },
    me: {
      season: "2027",
      rookie: false,
      sheet: { rows: [mine("Ash Reed", "DET"), mine("Bo Marsh", "BUF")], bench: [] },
    },
    finder: {
      takenIds: new Set(taken),
      taken: taken.map((key) => ({ playerId: "9", key, by: "Pat's Team, 4.02" })),
    },
  } as unknown as PanelView;
}

const state = (report: unknown = null): DraftNow["state"] =>
  ({ advice: null, report }) as unknown as DraftNow["state"];

function open(now: Partial<DraftNow> = {}) {
  const store = makeNowStore();
  store.set({ view: view(), state: state(), ...now });
  const shown = render(
    <DraftNowContext.Provider value={store}>
      <DraftFacts player={player} row={{ chance: 0.4 }} byes={BYES} tag={undefined} />
    </DraftNowContext.Provider>,
  );
  return { ...shown, store };
}

describe("what the view says of him", () => {
  it("is what the row and the panel hold, and nothing for what they don't", () => {
    const facts = draftFacts(
      { player, row: { projectedPoints: 201.3, role: "Starts at WR" }, byes: BYES },
      { view: view(), state: state() },
    );
    expect(facts.map((f) => [f.name, f.value])).toEqual([
      ["Projected", "201.3"],
      ["Bye", "Week 10"],
      ["On your team", "Starts at WR"],
    ]);
    expect(facts[1]?.under).toBe("also off: Ash Reed");
    expect(draftFacts({ player, row: {}, byes: null }, null)).toEqual([]);
  });

  it("takes the odds from the report while others pick", () => {
    const report = { onTheClock: false, players: [{ playerId: "9", pNext: 0.25, adp: 31.5 }] };
    const facts = draftFacts(
      { player, row: {}, byes: null },
      { view: view(), state: state(report) },
    );
    expect(facts.map((f) => [f.name, f.value])).toEqual([
      ["Usual pick", "31.5"],
      ["There at 4.06", "25%"],
    ]);
  });
});

describe("the way at the foot", () => {
  it("drafts him in practice, once", () => {
    const take = vi.fn();
    open({ practice: true, take });
    fireEvent.click(screen.getByRole("button", { name: "Draft Milo Underhill" }));
    expect(take).toHaveBeenCalledExactlyOnceWith("sleeper:9");
  });

  it("has no button in practice off the person's turn", () => {
    open({ practice: true });
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("copies his name in a live draft", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    open();
    fireEvent.click(screen.getByRole("button", { name: "Copy name" }));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith("Milo Underhill");
  });

  it("says who took him while the view was open, and the button goes", () => {
    const { store } = open({ practice: true, take: vi.fn() });
    void act(() => store.set({ view: view(["sleeper:9"]), state: state(), practice: true }));
    expect(screen.getByRole("status").textContent).toBe("Just taken by Pat's Team.");
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("what is asked once the view is open", () => {
  it("asks only then, and says nothing of what fails", async () => {
    vi.stubGlobal("IntersectionObserver", undefined);
    const asked: string[] = [];
    const fetch = vi.fn((url: string) => {
      asked.push(url);
      return Promise.reject(new Error("offline"));
    });
    render(
      <DraftFacts
        player={player}
        row={{}}
        byes={null}
        tag={undefined}
        from={{ serverUrl: "https://x.test", token: "key", fetch }}
      />,
    );
    await vi.waitFor(() => expect(asked.length).toBeGreaterThan(0));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Copy name" })).toBeTruthy();
  });
});

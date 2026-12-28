/** The practice drafts a browser has finished: kept, compared and shown. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut, TeamReport } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { Finished } from "../src/practice/Finished";
import { DEFAULT_SETTINGS, type PracticeState } from "../src/practice/load";
import { PastChart, PastDrafts } from "../src/practice/Past";
import {
  compared,
  forgetPast,
  gradesBySpot,
  kindOf,
  loadLast,
  loadPast,
  MAX_PAST,
  PAST_KEY,
  pastOf,
  rememberPast,
  saveLast,
  freshLast,
  type PastDraft,
} from "../src/practice/past-list";

afterEach(cleanup);

/** An auction's money, all spent. */
const MONEY: AuctionOut = {
  budget: 200,
  budgetLeft: 0,
  maxBid: 0,
  spotsLeft: 0,
  phase: null,
  block: null,
  lastSale: null,
};

const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;

function memory(): TextStore & { data: Record<string, string> } {
  const data: Record<string, string> = {};
  return {
    data,
    getItem: (key) => data[key] ?? null,
    setItem: (key, value) => {
      data[key] = value;
    },
  };
}

function past(n: number, extra: Partial<PastDraft> = {}): PastDraft {
  return {
    draftId: id(n),
    at: 1_798_000_000_000 + n,
    kind: "k",
    label: "12 teams · PPR",
    teams: 12,
    auction: false,
    slot: n,
    grade: "B+",
    rank: 3,
    playoffs: 0.6,
    helped: 0,
    choices: [],
    team: [
      { playerId: "9509", name: "Bijan Robinson", position: "RB", nflTeam: "ATL", at: "1.02" },
    ],
    ...extra,
  };
}

function draft(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: id(1),
    slot: 4,
    managerId: "m4",
    teams: 12,
    rounds: 15,
    picksMade: 180,
    totalPicks: 180,
    complete: true,
    auction: null,
    byHand: false,
    mine: [
      {
        pickNo: 21,
        round: 2,
        team: "You",
        isYou: true,
        name: "Nico Collins",
        position: "WR",
        price: null,
        playerId: "7569",
        nflTeam: "HOU",
      },
    ],
    ...extra,
  } as PracticeState;
}

const REPORT = { managerId: "m4", grade: "A-", powerRank: 2, playoffs: 0.71 } as TeamReport;

describe("keeping finished drafts", () => {
  it("keeps the newest first, one entry a draft, and at most the limit", () => {
    const store = memory();
    for (let n = 1; n <= MAX_PAST + 3; n++) rememberPast(store, past(n));
    expect(loadPast(store)).toHaveLength(MAX_PAST);
    expect(loadPast(store)[0]?.draftId).toBe(id(MAX_PAST + 3));
    // A reload of the end hears the report again: same place, same date.
    rememberPast(store, past(20, { at: 1_799_000_000_000, grade: "A" }));
    const again = loadPast(store);
    expect(again).toHaveLength(MAX_PAST);
    expect(again.find((d) => d.draftId === id(20))).toMatchObject({ grade: "A", at: past(20).at });
    forgetPast(store);
    expect(loadPast(store)).toEqual([]);
  });

  it("drops what it can't read, and never throws on a full or broken storage", () => {
    const store = memory();
    store.data[PAST_KEY] = "{oops";
    expect(loadPast(store)).toEqual([]);
    store.data[PAST_KEY] = JSON.stringify([
      past(1),
      null,
      { ...past(2), draftId: "x" },
      { ...past(3), slot: "4" },
      { ...past(4), playoffs: 7, team: [null, { name: "A" }] },
    ]);
    expect(loadPast(store).map((d) => d.draftId)).toEqual([id(1), id(4)]);
    expect(loadPast(store)[1]).toMatchObject({ playoffs: null, team: [] });
    const full: TextStore = {
      getItem: () => null,
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(rememberPast(full, past(1))).toEqual([past(1)]);
  });

  it("remembers what a draft was started with, for that draft only", () => {
    const store = memory();
    saveLast(store, { ...freshLast(id(1), DEFAULT_SETTINGS), helped: 2 });
    expect(loadLast(store, id(1))).toEqual({
      draftId: id(1),
      settings: DEFAULT_SETTINGS,
      helped: 2,
      choices: [],
      alone: false,
    });
    expect(loadLast(store, id(2))).toBeNull();
    expect(loadLast(store, null)).toBeNull();
  });

  it("writes down the team with where each player was taken", () => {
    const last = { ...freshLast(id(1), DEFAULT_SETTINGS), helped: 3 };
    const kept = pastOf(draft(), REPORT, last, 5);
    expect(kept).toMatchObject({ slot: 4, grade: "A-", rank: 2, playoffs: 0.71, helped: 3, at: 5 });
    expect(kept.label).toBe("12 teams · PPR");
    expect(kept.team[0]).toMatchObject({ name: "Nico Collins", at: "2.09" });
  });
});

describe("what is compared with what", () => {
  it("the draft spot doesn't matter; the settings, the league and the money do", () => {
    const kind = (extra: object): string => kindOf({ ...DEFAULT_SETTINGS, ...extra }, draft());
    expect(kind({ slot: 3 })).toBe(kind({ slot: null }));
    expect(kind({ budget: 100 })).toBe(kind({}));
    expect(kind({ scoring: "std" })).not.toBe(kind({}));
    expect(kind({ slots: { QB: 1, BN: 5 } })).not.toBe(kind({ slots: { QB: 1, BN: 6 } }));
    expect(kind({ draftType: "auction", budget: 100 })).not.toBe(kind({ draftType: "auction" }));
    expect(kind({ sleeperLeague: "12", team: "a" })).toBe("sleeper:12");
    expect(kind({ espnLeague: "34" })).toBe("espn:34");
  });

  it("says how it went against the others of its kind", () => {
    const now = past(9, { playoffs: 0.7, rank: 1 });
    const other = past(8, { playoffs: 0.9, kind: "other" });
    expect(compared(now, [now, other])).toMatch(/^1st of 12, with 70% playoff odds\. Draft again/);
    expect(compared(now, [now, past(2), past(3)])).toContain("your best in 3 drafts");
    expect(compared(now, [now, past(2, { playoffs: 0.704 })])).toContain("level with your best");
    expect(compared(now, [now, past(2, { playoffs: 0.8 }), past(3)])).toBe(
      "1st of 12, with 70% playoff odds. Your best of 3 is 80%, from spot 2.",
    );
    expect(compared(past(1, { playoffs: null }), [])).toBe("3rd of 12 in the power ranking.");
  });

  it("knows the newest grade from each spot", () => {
    const list = [past(5, { slot: 2, grade: "A" }), past(4, { slot: 2, grade: "C" }), past(3)];
    expect([...gradesBySpot("k", list)]).toEqual([
      [2, "A"],
      [3, "B+"],
    ]);
  });
});

describe("the list on the first screen", () => {
  it("shows five, then all, and asks before it clears them", () => {
    const onClear = vi.fn();
    const seven = [1, 2, 3, 4, 5, 6, 7].map((n) => past(n));
    render(<PastDrafts past={seven} onClear={onClear} />);
    expect(screen.getAllByText(/^Spot/)).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show all 7" }));
    expect(screen.getAllByText(/^Spot/)).toHaveLength(7);
    fireEvent.click(screen.getByRole("button", { name: "Clear the list" }));
    expect(onClear).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, clear them" }));
    expect(onClear).toHaveBeenCalledOnce();
  });

  it("keeps the keyboard's place: a second Enter on Clear the list clears nothing", () => {
    const onClear = vi.fn();
    const seven = [1, 2, 3, 4, 5, 6, 7].map((n) => past(n));
    const list = (drafts: readonly PastDraft[]) => (
      <>
        <h1>Practice draft</h1>
        <PastDrafts past={drafts} onClear={onClear} />
      </>
    );
    const { container, rerender } = render(list(seven));
    // A keyboard's press: focus is on the button first.
    const press = (name: string): void => {
      const button = screen.getByRole("button", { name });
      button.focus();
      fireEvent.click(button);
    };
    press("Show all 7");
    expect(document.activeElement).toBe(container.querySelectorAll(".otp-past-list summary")[5]);
    const asked = (): HTMLElement =>
      screen.getByRole("group", { name: "Clear all 7? They are kept only in this browser." });
    press("Clear the list");
    expect(document.activeElement).toBe(asked());
    press("Keep them");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Clear the list" }));
    press("Clear the list");
    fireEvent.keyDown(asked(), { key: "Escape" });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Clear the list" }));
    expect(onClear).not.toHaveBeenCalled();
    press("Clear the list");
    press("Yes, clear them");
    expect(onClear).toHaveBeenCalledOnce();
    rerender(list([]));
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
  });

  it("isn't there before the first draft; the chart needs two", () => {
    const { container } = render(
      <>
        <PastDrafts past={[]} onClear={() => undefined} />
        <PastChart draft={past(1)} past={[past(1), past(2, { kind: "other" })]} />
      </>,
    );
    expect(container.textContent).toBe("");
  });
});

describe("the end of a draft", () => {
  function api(status = 201) {
    const fetch = vi.fn((_url: string, _init: { body?: string }) =>
      Promise.resolve({
        status,
        json: () =>
          Promise.resolve(status === 201 ? draft({ draftId: id(2) }) : { detail: "Busy" }),
      }),
    );
    return { fetch, client: { fetch, baseUrl: "https://otc.example", token: "k" } };
  }
  const settings = { ...DEFAULT_SETTINGS, slot: 4 };
  const room = { draftId: id(4), teams: 12, auction: null, mine: [] };

  it("drafts again from the spot chosen, with the same settings", async () => {
    const { fetch, client } = api();
    const onStarted = vi.fn();
    const now = past(4, { slot: 4 });
    render(
      <Finished
        storage={{ getItem: () => null, setItem: () => undefined }}
        {...room}
        api={client}
        result={now}
        noReport={false}
        past={[now, past(2, { grade: "A" })]}
        settings={settings}
        onStarted={onStarted}
      />,
    );
    const spot = screen.getByLabelText<HTMLSelectElement>("Draft spot");
    expect(spot.value).toBe("4");
    expect(spot.textContent).toContain("Spot 2 (last time A)");
    fireEvent.change(spot, { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft again" }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledOnce());
    expect(JSON.parse(fetch.mock.calls[0]?.[1].body ?? "{}")).toEqual({ ...settings, slot: 2 });
  });

  it("a random spot is sent as none", async () => {
    const { fetch, client } = api();
    render(
      <Finished
        storage={{ getItem: () => null, setItem: () => undefined }}
        {...room}
        api={client}
        result={null}
        noReport={false}
        past={[]}
        settings={DEFAULT_SETTINGS}
        onStarted={() => undefined}
      />,
    );
    expect(screen.getByText("Your grade is on its way.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Draft again" }));
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(JSON.parse(fetch.mock.calls[0]?.[1].body ?? "{}")).toMatchObject({ slot: null });
  });

  it("in a league, practices from the spot asked, or keeps the league's own", async () => {
    const { fetch, client } = api();
    const league = { ...DEFAULT_SETTINGS, sleeperLeague: "12", team: "a" };
    render(
      <Finished
        storage={{ getItem: () => null, setItem: () => undefined }}
        {...room}
        teams={10}
        api={client}
        result={null}
        noReport
        past={[]}
        settings={league}
        onStarted={() => undefined}
      />,
    );
    const spot = screen.getByLabelText<HTMLSelectElement>("Draft spot");
    expect(spot.value).toBe("0");
    expect(spot.options[0]?.textContent).toBe("Same as league");
    expect(spot.options).toHaveLength(11); // the league's ten, not the form's twelve
    fireEvent.change(spot, { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft again" }));
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(JSON.parse(fetch.mock.calls[0]?.[1].body ?? "{}")).toMatchObject({
      sleeperLeague: "12",
      slot: 7,
    });
  });

  it("an auction has no spots, a refusal is said, unknown settings offer nothing", async () => {
    const { client } = api(503);
    const shown = (s: typeof settings | null) => (
      <Finished
        storage={{ getItem: () => null, setItem: () => undefined }}
        {...room}
        auction={MONEY}
        api={client}
        result={null}
        noReport
        past={[]}
        settings={s}
        onStarted={() => undefined}
      />
    );
    const { rerender } = render(shown(settings));
    expect(screen.getByText("There is no grade for this draft.")).toBeTruthy();
    expect(screen.queryByLabelText("Draft spot")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Draft again" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Busy");
    rerender(shown(null));
    expect(screen.queryByRole("button", { name: "Draft again" })).toBeNull();
  });
});

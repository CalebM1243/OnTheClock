/** The day's headlines about the players being chosen between, on the card's top row (#3267). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { HeadlineOut } from "../src/core/api.gen";
import type { DraftState } from "../src/core/state";
import { buildView, type PanelView } from "../src/core/view";
import { chipWords, toldOf, turnNews, wanted } from "../src/dashboard/TurnNews";
import { Panel } from "../src/ui/Panel";
import { TurnNewsSlot } from "../src/ui/turn-news-slot";
import { NOW, demoState, settle } from "./helpers";

const SLOT = 7;
const HOUR = 3_600_000;

beforeEach(() => vi.useFakeTimers({ now: NOW }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  localStorage.clear();
});

const viewOf = (state: DraftState): PanelView => buildView(state, SLOT, NOW);

/** The demo draft, `picks` picks before the person's turn; 0 is their turn. */
function state(picks: number, pickNo = 31 + picks): DraftState {
  const made = demoState();
  const live = structuredClone(made.live!) as any;
  const manager = live.snapshot.context.slotToManagerId[SLOT];
  for (const turn of live.snapshot.turns)
    if (turn.managerId === manager) Object.assign(turn, { nextPickNo: pickNo, picksBefore: picks });
  const other = live.snapshot.context.slotToManagerId[SLOT + 1];
  const up = picks === 0 ? manager : other;
  live.snapshot.onTheClock = { ...live.snapshot.onTheClock, managerId: up, originalManagerId: up };
  live.snapshot.onTheClock.slot = picks === 0 ? SLOT : SLOT + 1;
  return { ...made, live };
}

const ids = (view: PanelView) =>
  view.advice.listed.map((row) => row.playerId.replace("sleeper:", ""));

function headline(playerId: string, n = 1, hours = 2): HeadlineOut {
  return {
    time: new Date(NOW - hours * HOUR).toISOString(),
    site: "example.com",
    title: `Story ${n} about ${playerId}`,
    url: `https://example.com/${playerId}/${n}`,
    players: [{ playerId, espnId: null, name: "X", position: "RB", team: "SF" }],
  };
}

interface Server {
  headlines: HeadlineOut[];
  status: number;
  lastRead: string;
}

function page(server: Partial<Server> = {}) {
  const held: Server = {
    headlines: [],
    status: 200,
    lastRead: new Date(NOW).toISOString(),
    ...server,
  };
  const fetch = vi.fn((_url: string) =>
    Promise.resolve({
      status: held.status,
      ok: held.status === 200,
      json: () =>
        Promise.resolve({ headlines: held.headlines, lastRead: held.lastRead, next: null }),
    }),
  );
  const store = { state: state(9) };
  const news = turnNews({
    serverUrl: "https://app.example",
    token: "k".repeat(24),
    fetch: fetch,
    store,
    slot: SLOT,
  });
  const panel = (view: PanelView) => (
    <TurnNewsSlot.Provider value={news}>
      <Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />
    </TurnNewsSlot.Provider>
  );
  const drawn = render(panel(viewOf(store.state)));
  const at = async (to: DraftState) => {
    store.state = to;
    await act(async () => {
      drawn.rerender(panel(viewOf(to)));
      await settle();
    });
    // The answer's own drawing.
    await act(async () => {
      await settle();
    });
  };
  return { held, fetch, at };
}

const line = () => screen.queryByRole("button", { name: /^News:/ });

const first = () => ids(viewOf(state(0)))[0]!;

describe("the words", () => {
  it("names the first player and counts the rest", () => {
    expect(chipWords(["A"])).toBe("News: A");
    expect(chipWords(["A", "B"])).toBe("News: A +1");
    expect(chipWords(["A", "B", "C", "D", "E"])).toBe("News: A +4");
  });

  it("keeps 48 hours, two stories each, in the advice's order", () => {
    const rows = wanted(viewOf(state(0)).advice);
    const [a, b] = rows.map((row) => row.playerId.replace("sleeper:", ""));
    const told = toldOf(
      rows,
      [headline(b!, 1, 48), headline(a!, 1, 49), headline(a!, 2), headline(a!, 3), headline(a!, 4)],
      NOW,
    );
    expect(told.map((t) => [t.row.playerId, t.headlines.length])).toEqual([
      [rows[0]!.playerId, 2],
      [rows[1]!.playerId, 1],
    ]);
    expect(toldOf(rows, [headline(a!, 1, 49)], NOW)).toEqual([]);
  });

  it("takes the toss-up and five more", () => {
    const { advice } = viewOf(state(0));
    const toss = 1 + advice.best!.level.length;
    expect(wanted(advice).length).toBe(Math.min(advice.listed.length, toss + 5));
  });
});

describe("the button", () => {
  it("asks three picks away, not before, and shows who was written about", async () => {
    const at = page({ headlines: [headline(first())] });
    await at.at(state(4));
    expect(at.fetch).not.toHaveBeenCalled();
    await at.at(state(3));
    expect(at.fetch).toHaveBeenCalledTimes(1);
    expect(at.fetch.mock.calls[0]![0]).toContain("/api/v1/headlines?players=");
    expect(at.fetch.mock.calls[0]![0]).toContain("days=2");
    expect(line()).not.toBeNull();
    expect(screen.queryByRole("link", { name: /Story 1/ })).toBeNull();
    fireEvent.click(line()!);
    const story = screen.getByRole("link", { name: /Story 1/ });
    expect(story.getAttribute("target")).toBe("_blank");
    expect(screen.queryByText(/No new headlines since/)).toBeNull();
  });

  it("is not there without news, and says when the source has gone quiet", async () => {
    const quiet = page();
    await quiet.at(state(2));
    expect(line()).toBeNull();
    cleanup();
    const old = new Date(NOW - 8 * HOUR).toISOString();
    const at = page({ headlines: [headline(first())], lastRead: old });
    await at.at(state(2));
    fireEvent.click(line()!);
    expect(screen.getByText(/No new headlines since/)).toBeTruthy();
  });

  it("does not ask again for the same names, nor within 30 seconds", async () => {
    const at = page({ headlines: [headline(first())] });
    await at.at(state(2));
    await at.at(state(1));
    await at.at(state(0));
    expect(at.fetch).toHaveBeenCalledTimes(1);
    // The next turn: a new question, but not at once.
    await at.at(state(2, 50));
    expect(at.fetch).toHaveBeenCalledTimes(1);
    expect(line()).toBeNull();
    vi.setSystemTime(NOW + 31_000);
    await at.at(state(2, 50));
    expect(at.fetch).toHaveBeenCalledTimes(2);
  });

  it("drops an answer for a turn that is over", async () => {
    const at = page({ headlines: [headline(first())] });
    await at.at(state(0));
    expect(line()).not.toBeNull();
    await at.at(state(9, 50));
    expect(line()).toBeNull();
  });

  it("costs nothing when headlines are off or fail", async () => {
    const off = page({ status: 404 });
    await off.at(state(2));
    vi.setSystemTime(NOW + 31_000);
    await off.at(state(2, 50));
    expect(off.fetch).toHaveBeenCalledTimes(1);
    expect(line()).toBeNull();
    cleanup();
    const failed = page({ status: 500 });
    await failed.at(state(2));
    expect(line()).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
